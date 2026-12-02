"""Students and Departments REST API blueprint."""

from __future__ import annotations

from flask import Blueprint, jsonify, request
from sqlalchemy import asc, desc, exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models import Course, Department, Enrollment, Student, User
from app.rbac import get_current_user, login_required, roles_required, teacher_owns_course, teacher_teaches_student
from app.validators import ValidationError, clean_int, handle_integrity_error, validate_student_payload

students_bp = Blueprint("students", __name__, url_prefix="/api/v1")

SORT_COLUMNS = {
    "roll_no": Student.roll_no,
    "name": Student.name,
    "semester": Student.semester,
    "department": Department.name,
    "id": Student.id,
}


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@students_bp.get("/departments")
@login_required
def list_departments():
    """Return all academic departments ordered by name."""
    depts = db.session.execute(select(Department).order_by(Department.name.asc())).scalars().all()
    return jsonify({"departments": [d.to_dict() for d in depts]})


@students_bp.get("/students")
@roles_required("admin", "teacher", "student")
def list_students():
    """List students scoped by role with server-side search, filter, sort, and pagination."""
    user = get_current_user()
    page = clean_int(request.args.get("page", 1), "page", min_val=1, max_val=100000)
    per_page = clean_int(request.args.get("per_page", 20), "per_page", min_val=1, max_val=100)
    q = (request.args.get("q") or "").strip()
    dept_id_raw = request.args.get("department_id")
    sem_raw = request.args.get("semester")
    course_id_raw = request.args.get("course_id")
    sort_key = request.args.get("sort", "roll_no")
    order_dir = (request.args.get("order") or "asc").lower()

    if sort_key not in SORT_COLUMNS:
        sort_key = "roll_no"
    sort_expr = asc(SORT_COLUMNS[sort_key]) if order_dir != "desc" else desc(SORT_COLUMNS[sort_key])

    stmt = select(Student).join(Department, Student.department_id == Department.id).options(
        joinedload(Student.department)
    )

    if user.role == "student":
        stmt = stmt.where(Student.id == user.student_id)
    elif user.role == "teacher":
        # Scope strictly to students enrolled in courses assigned to this teacher
        enrolled_in_teacher_course = exists(
            select(Enrollment.id)
            .join(Course, Enrollment.course_id == Course.id)
            .where(Enrollment.student_id == Student.id, Course.faculty_id == user.faculty_id)
        )
        stmt = stmt.where(enrolled_in_teacher_course)

    if course_id_raw:
        course_id = clean_int(course_id_raw, "course_id", min_val=1, max_val=1000000)
        if user.role == "teacher" and not teacher_owns_course(user, course_id):
            return jsonify({"error": "You are not assigned to the requested course."}), 403
        if user.role == "student":
            enrolled = db.session.execute(
                select(Enrollment.id).where(
                    Enrollment.student_id == user.student_id, Enrollment.course_id == course_id
                )
            ).scalar_one_or_none()
            if enrolled is None:
                return jsonify({"error": "You are not enrolled in the requested course."}), 403
        stmt = stmt.where(
            exists(
                select(Enrollment.id).where(
                    Enrollment.student_id == Student.id, Enrollment.course_id == course_id
                )
            )
        )

    if dept_id_raw:
        dept_id = clean_int(dept_id_raw, "department_id", min_val=1, max_val=1000000)
        stmt = stmt.where(Student.department_id == dept_id)

    if sem_raw:
        semester = clean_int(sem_raw, "semester", min_val=1, max_val=8)
        stmt = stmt.where(Student.semester == semester)

    if q:
        escaped = f"%{_escape_like(q)}%"
        stmt = stmt.where(
            or_(
                Student.name.ilike(escaped, escape="\\"),
                Student.roll_no.ilike(escaped, escape="\\"),
            )
        )

    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total = db.session.execute(count_stmt).scalar_one()

    items = (
        db.session.execute(stmt.order_by(sort_expr, Student.id.asc()).offset((page - 1) * per_page).limit(per_page))
        .scalars()
        .all()
    )
    pages = max(1, (total + per_page - 1) // per_page)
    return jsonify(
        {
            "items": [s.to_dict() for s in items],
            "total": total,
            "page": page,
            "per_page": per_page,
            "pages": pages,
        }
    )


@students_bp.get("/students/<int:student_id>")
@roles_required("admin", "teacher", "student")
def get_student(student_id: int):
    """Fetch a single student record with horizontal access enforcement."""
    user = get_current_user()
    if user.role == "student" and user.student_id != student_id:
        return jsonify({"error": "You may only view your own student profile."}), 403
    if user.role == "teacher" and not teacher_teaches_student(user, student_id):
        return jsonify({"error": "You can only view students enrolled in your courses."}), 403

    student = db.session.execute(
        select(Student).options(joinedload(Student.department)).where(Student.id == student_id)
    ).scalar_one_or_none()
    if student is None:
        return jsonify({"error": "Student not found."}), 404
    return jsonify({"student": student.to_dict()})


@students_bp.post("/students")
@roles_required("admin")
def create_student():
    """Create a new student (and optional login account)."""
    try:
        cleaned = validate_student_payload(request.get_json(silent=True), partial=False)
    except ValidationError as exc:
        return exc.to_response()

    dept = db.session.get(Department, cleaned["department_id"])
    if dept is None:
        return (
            jsonify(
                {
                    "error": "Selected department does not exist.",
                    "fields": {"department_id": "Invalid department."},
                }
            ),
            422,
        )

    username = cleaned.pop("username", None)
    password = cleaned.pop("password", None)
    if (username and not password) or (password and not username):
        return (
            jsonify(
                {
                    "error": "Provide both username and password when creating a student login.",
                    "fields": {
                        "username": "Required with password.",
                        "password": "Required with username.",
                    },
                }
            ),
            422,
        )

    student = Student(**cleaned)
    try:
        db.session.add(student)
        db.session.flush()
        if username and password:
            user = User(username=username, role="student", student_id=student.id, is_active=True)
            user.set_password(password)
            db.session.add(user)
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        return handle_integrity_error(exc, "Unable to create student.")

    student = db.session.execute(
        select(Student).options(joinedload(Student.department)).where(Student.id == student.id)
    ).scalar_one()
    return jsonify({"message": "Student created successfully.", "student": student.to_dict()}), 201


@students_bp.put("/students/<int:student_id>")
@roles_required("admin")
def update_student(student_id: int):
    """Update an existing student's details."""
    student = db.session.get(Student, student_id)
    if student is None:
        return jsonify({"error": "Student not found."}), 404

    try:
        cleaned = validate_student_payload(request.get_json(silent=True), partial=True)
    except ValidationError as exc:
        return exc.to_response()

    cleaned.pop("username", None)
    cleaned.pop("password", None)

    if "department_id" in cleaned and db.session.get(Department, cleaned["department_id"]) is None:
        return (
            jsonify(
                {
                    "error": "Selected department does not exist.",
                    "fields": {"department_id": "Invalid department."},
                }
            ),
            422,
        )

    for key, val in cleaned.items():
        setattr(student, key, val)

    try:
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        return handle_integrity_error(exc, "Unable to update student.")

    student = db.session.execute(
        select(Student).options(joinedload(Student.department)).where(Student.id == student.id)
    ).scalar_one()
    return jsonify({"message": "Student updated successfully.", "student": student.to_dict()})


@students_bp.delete("/students/<int:student_id>")
@roles_required("admin")
def delete_student(student_id: int):
    """Delete a student record (cascades enrollments, attendance, marks, and user)."""
    student = db.session.get(Student, student_id)
    if student is None:
        return jsonify({"error": "Student not found."}), 404

    try:
        db.session.delete(student)
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        return handle_integrity_error(exc, "Unable to delete student.")

    return jsonify({"message": "Student deleted successfully."})
