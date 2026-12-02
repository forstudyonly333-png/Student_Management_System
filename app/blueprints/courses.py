"""Courses and Enrollments REST API blueprint."""

from __future__ import annotations

from flask import Blueprint, jsonify, request
from sqlalchemy import asc, desc, exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models import Course, Department, Enrollment, Faculty, Student
from app.rbac import get_current_user, roles_required, teacher_owns_course
from app.validators import (
    ValidationError,
    clean_int,
    handle_integrity_error,
    require_json_object,
    validate_course_payload,
)

courses_bp = Blueprint("courses", __name__, url_prefix="/api/v1/courses")

SORT_COLUMNS = {
    "code": Course.code,
    "name": Course.name,
    "semester": Course.semester,
    "credits": Course.credits,
    "id": Course.id,
}


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@courses_bp.get("")
@roles_required("admin", "teacher", "student")
def list_courses():
    """List courses scoped by role with search, filter, sort, and pagination."""
    user = get_current_user()
    page = clean_int(request.args.get("page", 1), "page", min_val=1, max_val=100000)
    per_page = clean_int(request.args.get("per_page", 20), "per_page", min_val=1, max_val=100)
    q = (request.args.get("q") or "").strip()
    sem_raw = request.args.get("semester")
    dept_id_raw = request.args.get("department_id")
    sort_key = request.args.get("sort", "code")
    order_dir = (request.args.get("order") or "asc").lower()

    if sort_key not in SORT_COLUMNS:
        sort_key = "code"
    sort_expr = asc(SORT_COLUMNS[sort_key]) if order_dir != "desc" else desc(SORT_COLUMNS[sort_key])

    enroll_counts = (
        select(Enrollment.course_id, func.count(Enrollment.id).label("enrolled_count"))
        .group_by(Enrollment.course_id)
        .subquery()
    )

    stmt = (
        select(Course, func.coalesce(enroll_counts.c.enrolled_count, 0))
        .join(Faculty, Course.faculty_id == Faculty.id)
        .outerjoin(enroll_counts, Course.id == enroll_counts.c.course_id)
        .options(joinedload(Course.faculty).joinedload(Faculty.department))
    )

    if user.role == "teacher":
        stmt = stmt.where(Course.faculty_id == user.faculty_id)
    elif user.role == "student":
        stmt = stmt.where(
            exists(
                select(Enrollment.id).where(
                    Enrollment.course_id == Course.id, Enrollment.student_id == user.student_id
                )
            )
        )

    if sem_raw:
        semester = clean_int(sem_raw, "semester", min_val=1, max_val=8)
        stmt = stmt.where(Course.semester == semester)

    if dept_id_raw:
        dept_id = clean_int(dept_id_raw, "department_id", min_val=1, max_val=1000000)
        stmt = stmt.where(Faculty.department_id == dept_id)

    if q:
        escaped = f"%{_escape_like(q)}%"
        stmt = stmt.where(
            or_(
                Course.code.ilike(escaped, escape="\\"),
                Course.name.ilike(escaped, escape="\\"),
            )
        )

    count_stmt = select(func.count()).select_from(
        stmt.with_only_columns(Course.id).order_by(None).subquery()
    )
    total = db.session.execute(count_stmt).scalar_one()

    rows = db.session.execute(
        stmt.order_by(sort_expr, Course.id.asc()).offset((page - 1) * per_page).limit(per_page)
    ).all()

    items = []
    for course, enrolled_count in rows:
        item = course.to_dict()
        item["enrolled_count"] = int(enrolled_count)
        items.append(item)

    pages = max(1, (total + per_page - 1) // per_page)
    return jsonify(
        {
            "items": items,
            "total": total,
            "page": page,
            "per_page": per_page,
            "pages": pages,
        }
    )


@courses_bp.get("/<int:course_id>")
@roles_required("admin", "teacher", "student")
def get_course(course_id: int):
    """Fetch a single course if the caller has permission."""
    user = get_current_user()
    if user.role == "teacher" and not teacher_owns_course(user, course_id):
        return jsonify({"error": "You can only view courses assigned to you."}), 403
    if user.role == "student":
        enrolled = db.session.execute(
            select(Enrollment.id).where(
                Enrollment.course_id == course_id, Enrollment.student_id == user.student_id
            )
        ).scalar_one_or_none()
        if enrolled is None:
            return jsonify({"error": "You can only view courses you are enrolled in."}), 403

    course = db.session.execute(
        select(Course)
        .options(joinedload(Course.faculty).joinedload(Faculty.department))
        .where(Course.id == course_id)
    ).scalar_one_or_none()
    if course is None:
        return jsonify({"error": "Course not found."}), 404

    enrolled_count = db.session.execute(
        select(func.count(Enrollment.id)).where(Enrollment.course_id == course_id)
    ).scalar_one()
    payload = course.to_dict()
    payload["enrolled_count"] = int(enrolled_count)
    return jsonify({"course": payload})


@courses_bp.post("")
@roles_required("admin")
def create_course():
    """Create a new course assigned to a faculty member."""
    try:
        cleaned = validate_course_payload(request.get_json(silent=True), partial=False)
    except ValidationError as exc:
        return exc.to_response()

    if db.session.get(Faculty, cleaned["faculty_id"]) is None:
        return (
            jsonify(
                {
                    "error": "Selected faculty member does not exist.",
                    "fields": {"faculty_id": "Invalid faculty member."},
                }
            ),
            422,
        )

    course = Course(**cleaned)
    try:
        db.session.add(course)
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        return handle_integrity_error(exc, "Unable to create course.")

    course = db.session.execute(
        select(Course)
        .options(joinedload(Course.faculty).joinedload(Faculty.department))
        .where(Course.id == course.id)
    ).scalar_one()
    payload = course.to_dict()
    payload["enrolled_count"] = 0
    return jsonify({"message": "Course created successfully.", "course": payload}), 201


@courses_bp.put("/<int:course_id>")
@roles_required("admin")
def update_course(course_id: int):
    """Update a course's details."""
    course = db.session.get(Course, course_id)
    if course is None:
        return jsonify({"error": "Course not found."}), 404

    try:
        cleaned = validate_course_payload(request.get_json(silent=True), partial=True)
    except ValidationError as exc:
        return exc.to_response()

    if "faculty_id" in cleaned and db.session.get(Faculty, cleaned["faculty_id"]) is None:
        return (
            jsonify(
                {
                    "error": "Selected faculty member does not exist.",
                    "fields": {"faculty_id": "Invalid faculty member."},
                }
            ),
            422,
        )

    for key, val in cleaned.items():
        setattr(course, key, val)

    try:
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        return handle_integrity_error(exc, "Unable to update course.")

    course = db.session.execute(
        select(Course)
        .options(joinedload(Course.faculty).joinedload(Faculty.department))
        .where(Course.id == course.id)
    ).scalar_one()
    return jsonify({"message": "Course updated successfully.", "course": course.to_dict()})


@courses_bp.delete("/<int:course_id>")
@roles_required("admin")
def delete_course(course_id: int):
    """Delete a course unless students are enrolled in it."""
    course = db.session.get(Course, course_id)
    if course is None:
        return jsonify({"error": "Course not found."}), 404

    enrollment_count = db.session.execute(
        select(func.count(Enrollment.id)).where(Enrollment.course_id == course_id)
    ).scalar_one()
    if enrollment_count > 0:
        return (
            jsonify(
                {
                    "error": (
                        f"Cannot delete course {course.code} because {enrollment_count} "
                        "student(s) are enrolled. Remove enrollments first."
                    )
                }
            ),
            409,
        )

    try:
        db.session.delete(course)
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        return handle_integrity_error(exc, "Cannot delete referenced course.")

    return jsonify({"message": "Course deleted successfully."})


@courses_bp.get("/<int:course_id>/enrollments")
@roles_required("admin", "teacher")
def list_course_enrollments(course_id: int):
    """List students enrolled in a course (Admin or owning Teacher only)."""
    user = get_current_user()
    course = db.session.get(Course, course_id)
    if course is None:
        return jsonify({"error": "Course not found."}), 404

    if user.role == "teacher" and not teacher_owns_course(user, course_id):
        return jsonify({"error": "You can only view enrollments for your assigned courses."}), 403

    stmt = (
        select(Enrollment)
        .join(Student, Enrollment.student_id == Student.id)
        .join(Department, Student.department_id == Department.id)
        .options(joinedload(Enrollment.student).joinedload(Student.department))
        .where(Enrollment.course_id == course_id)
        .order_by(Student.roll_no.asc())
    )

    if (request.args.get("all") or "").lower() == "true":
        rows = db.session.execute(stmt).scalars().all()
        items = [
            {
                "enrollment_id": e.id,
                "student_id": e.student.id,
                "roll_no": e.student.roll_no,
                "name": e.student.name,
                "email": e.student.email,
                "department_name": e.student.department.name if e.student.department else None,
                "semester": e.student.semester,
            }
            for e in rows
        ]
        return jsonify({"items": items, "total": len(items)})

    page = clean_int(request.args.get("page", 1), "page", min_val=1, max_val=100000)
    per_page = clean_int(request.args.get("per_page", 20), "per_page", min_val=1, max_val=100)
    total = db.session.execute(
        select(func.count(Enrollment.id)).where(Enrollment.course_id == course_id)
    ).scalar_one()
    rows = db.session.execute(stmt.offset((page - 1) * per_page).limit(per_page)).scalars().all()
    items = [
        {
            "enrollment_id": e.id,
            "student_id": e.student.id,
            "roll_no": e.student.roll_no,
            "name": e.student.name,
            "email": e.student.email,
            "department_name": e.student.department.name if e.student.department else None,
            "semester": e.student.semester,
        }
        for e in rows
    ]
    return jsonify(
        {
            "items": items,
            "total": total,
            "page": page,
            "per_page": per_page,
            "pages": max(1, (total + per_page - 1) // per_page),
        }
    )


@courses_bp.post("/<int:course_id>/enrollments")
@roles_required("admin")
def enroll_student(course_id: int):
    """Enroll a student into a course (Admin only)."""
    course = db.session.get(Course, course_id)
    if course is None:
        return jsonify({"error": "Course not found."}), 404

    try:
        data = require_json_object(request.get_json(silent=True), {"student_id"})
        student_id = clean_int(data.get("student_id"), "student_id", min_val=1, max_val=1000000)
    except ValidationError as exc:
        return exc.to_response()

    student = db.session.get(Student, student_id)
    if student is None:
        return (
            jsonify(
                {
                    "error": "Selected student does not exist.",
                    "fields": {"student_id": "Student not found."},
                }
            ),
            422,
        )

    enrollment = Enrollment(student_id=student_id, course_id=course_id)
    try:
        db.session.add(enrollment)
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        return handle_integrity_error(exc, "Unable to enroll student.")

    return (
        jsonify(
            {
                "message": f"Enrolled {student.roll_no} in {course.code}.",
                "enrollment": {
                    "id": enrollment.id,
                    "student_id": student.id,
                    "course_id": course.id,
                    "roll_no": student.roll_no,
                    "student_name": student.name,
                },
            }
        ),
        201,
    )


@courses_bp.delete("/<int:course_id>/enrollments/<int:enrollment_id>")
@roles_required("admin")
def remove_enrollment(course_id: int, enrollment_id: int):
    """Unenroll a student from a course (Admin only)."""
    enrollment = db.session.execute(
        select(Enrollment).where(Enrollment.id == enrollment_id, Enrollment.course_id == course_id)
    ).scalar_one_or_none()
    if enrollment is None:
        return jsonify({"error": "Enrollment record not found."}), 404

    db.session.delete(enrollment)
    db.session.commit()
    return jsonify({"message": "Enrollment removed successfully."})
