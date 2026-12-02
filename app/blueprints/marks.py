"""Marks REST API blueprint."""

from __future__ import annotations

from flask import Blueprint, jsonify, request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models import Course, Enrollment, Mark, Student
from app.rbac import get_current_user, roles_required, teacher_owns_course
from app.validators import (
    ValidationError,
    clean_float,
    clean_int,
    clean_string,
    handle_integrity_error,
    require_json_object,
)

marks_bp = Blueprint("marks", __name__, url_prefix="/api/v1/marks")


@marks_bp.get("")
@roles_required("admin", "teacher", "student")
def list_marks():
    """List marks scoped strictly by user role."""
    user = get_current_user()
    page = clean_int(request.args.get("page", 1), "page", min_val=1, max_val=100000)
    per_page = clean_int(request.args.get("per_page", 20), "per_page", min_val=1, max_val=100)
    course_id_raw = request.args.get("course_id")
    student_id_raw = request.args.get("student_id")
    assessment_raw = (request.args.get("assessment") or "").strip()

    stmt = (
        select(Mark)
        .join(Enrollment, Mark.enrollment_id == Enrollment.id)
        .join(Course, Enrollment.course_id == Course.id)
        .join(Student, Enrollment.student_id == Student.id)
        .options(
            joinedload(Mark.enrollment).joinedload(Enrollment.student),
            joinedload(Mark.enrollment).joinedload(Enrollment.course),
        )
    )

    if user.role == "teacher":
        stmt = stmt.where(Course.faculty_id == user.faculty_id)
    elif user.role == "student":
        stmt = stmt.where(Enrollment.student_id == user.student_id)

    if course_id_raw:
        course_id = clean_int(course_id_raw, "course_id", min_val=1, max_val=1000000)
        if user.role == "teacher" and not teacher_owns_course(user, course_id):
            return jsonify({"error": "You can only view marks for your assigned courses."}), 403
        stmt = stmt.where(Enrollment.course_id == course_id)

    if student_id_raw:
        student_id = clean_int(student_id_raw, "student_id", min_val=1, max_val=1000000)
        if user.role == "student" and student_id != user.student_id:
            return jsonify({"error": "You may only view your own marks."}), 403
        stmt = stmt.where(Enrollment.student_id == student_id)

    if assessment_raw:
        stmt = stmt.where(Mark.assessment == assessment_raw)

    count_stmt = select(func.count()).select_from(
        stmt.with_only_columns(Mark.id).order_by(None).subquery()
    )
    total = db.session.execute(count_stmt).scalar_one()

    rows = (
        db.session.execute(
            stmt.order_by(Course.code.asc(), Mark.assessment.asc(), Student.roll_no.asc())
            .offset((page - 1) * per_page)
            .limit(per_page)
        )
        .scalars()
        .all()
    )

    items = [
        {
            "id": m.id,
            "enrollment_id": m.enrollment_id,
            "assessment": m.assessment,
            "max_marks": m.max_marks,
            "obtained": m.obtained,
            "student_id": m.enrollment.student_id,
            "roll_no": m.enrollment.student.roll_no,
            "student_name": m.enrollment.student.name,
            "course_id": m.enrollment.course_id,
            "course_code": m.enrollment.course.code,
            "course_name": m.enrollment.course.name,
        }
        for m in rows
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


@marks_bp.get("/sheet")
@roles_required("admin", "teacher")
def marks_sheet():
    """Return enrolled students and existing marks for a course and assessment."""
    user = get_current_user()
    course_id_raw = request.args.get("course_id")
    if not course_id_raw:
        raise ValidationError("course_id is required.", {"course_id": "Select a course."})
    course_id = clean_int(course_id_raw, "course_id", min_val=1, max_val=1000000)

    course = db.session.get(Course, course_id)
    if course is None:
        return jsonify({"error": "Course not found."}), 404
    if user.role == "teacher" and not teacher_owns_course(user, course_id):
        return jsonify({"error": "You can only manage marks for your assigned courses."}), 403

    assessments = (
        db.session.execute(
            select(Mark.assessment)
            .join(Enrollment, Mark.enrollment_id == Enrollment.id)
            .where(Enrollment.course_id == course_id)
            .distinct()
            .order_by(Mark.assessment.asc())
        )
        .scalars()
        .all()
    )

    assessment_name = (request.args.get("assessment") or (assessments[0] if assessments else "Mid-Term 1")).strip()
    if assessment_name:
        assessment_name = clean_string(assessment_name, "assessment", min_len=1, max_len=50)

    mark_sub = (
        select(Mark.id, Mark.enrollment_id, Mark.max_marks, Mark.obtained)
        .where(Mark.assessment == assessment_name)
        .subquery()
    )

    rows = db.session.execute(
        select(
            Enrollment.id,
            Student.id,
            Student.roll_no,
            Student.name,
            mark_sub.c.id,
            mark_sub.c.max_marks,
            mark_sub.c.obtained,
        )
        .join(Student, Enrollment.student_id == Student.id)
        .outerjoin(mark_sub, Enrollment.id == mark_sub.c.enrollment_id)
        .where(Enrollment.course_id == course_id)
        .order_by(Student.roll_no.asc())
    ).all()

    existing_max = next((mx for _, _, _, _, _, mx, _ in rows if mx is not None), 50.0)
    items = [
        {
            "enrollment_id": enr_id,
            "student_id": stu_id,
            "roll_no": roll_no,
            "name": name,
            "mark_id": mark_id,
            "max_marks": max_marks if max_marks is not None else existing_max,
            "obtained": obtained if obtained is not None else "",
        }
        for enr_id, stu_id, roll_no, name, mark_id, max_marks, obtained in rows
    ]

    return jsonify(
        {
            "course_id": course_id,
            "course_code": course.code,
            "course_name": course.name,
            "assessment": assessment_name,
            "max_marks": existing_max,
            "existing_assessments": assessments,
            "items": items,
        }
    )


@marks_bp.post("/bulk")
@roles_required("admin", "teacher")
def bulk_save_marks():
    """Enter or update assessment marks for a course in bulk."""
    user = get_current_user()
    data = require_json_object(
        request.get_json(silent=True),
        {"course_id", "assessment", "max_marks", "records"},
    )

    course_id = clean_int(data.get("course_id"), "course_id", min_val=1, max_val=1000000)
    course = db.session.get(Course, course_id)
    if course is None:
        return jsonify({"error": "Course not found."}), 404
    if user.role == "teacher" and not teacher_owns_course(user, course_id):
        return jsonify({"error": "You can only enter marks for your assigned courses."}), 403

    assessment = clean_string(data.get("assessment"), "assessment", min_len=2, max_len=50)
    max_marks = clean_float(data.get("max_marks"), "max_marks", min_val=0.0, max_val=1000.0, gt_min=True)

    records = data.get("records")
    if not isinstance(records, list) or len(records) == 0:
        raise ValidationError("Provide at least one mark entry.", {"records": "Marks list cannot be empty."})

    valid_enrollments = set(
        db.session.execute(select(Enrollment.id).where(Enrollment.course_id == course_id)).scalars().all()
    )

    normalized: dict[int, float] = {}
    for idx, entry in enumerate(records):
        entry_dict = require_json_object(entry, {"enrollment_id", "obtained"})
        enrollment_id = clean_int(
            entry_dict.get("enrollment_id"), f"records[{idx}].enrollment_id", min_val=1, max_val=10000000
        )
        if enrollment_id not in valid_enrollments:
            return jsonify({"error": "Enrollment does not belong to the specified course."}), 403
        obtained = clean_float(
            entry_dict.get("obtained"),
            f"records[{idx}].obtained",
            min_val=0.0,
            max_val=max_marks,
        )
        normalized[enrollment_id] = obtained

    existing_marks = {
        m.enrollment_id: m
        for m in db.session.execute(
            select(Mark).where(
                Mark.enrollment_id.in_(normalized.keys()),
                Mark.assessment == assessment,
            )
        )
        .scalars()
        .all()
    }

    created = 0
    updated = 0
    for enrollment_id, obtained in normalized.items():
        if enrollment_id in existing_marks:
            existing_marks[enrollment_id].max_marks = max_marks
            existing_marks[enrollment_id].obtained = obtained
            updated += 1
        else:
            db.session.add(
                Mark(
                    enrollment_id=enrollment_id,
                    assessment=assessment,
                    max_marks=max_marks,
                    obtained=obtained,
                )
            )
            created += 1

    try:
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        return handle_integrity_error(exc, "Unable to save marks.")

    return jsonify(
        {
            "message": f"Marks saved for {assessment} ({created} created, {updated} updated).",
            "created": created,
            "updated": updated,
        }
    )


@marks_bp.put("/<int:mark_id>")
@roles_required("admin", "teacher")
def update_single_mark(mark_id: int):
    """Update an individual mark record."""
    user = get_current_user()
    mark = db.session.execute(
        select(Mark).options(joinedload(Mark.enrollment).joinedload(Enrollment.course)).where(Mark.id == mark_id)
    ).scalar_one_or_none()
    if mark is None:
        return jsonify({"error": "Mark record not found."}), 404

    if user.role == "teacher" and mark.enrollment.course.faculty_id != user.faculty_id:
        return jsonify({"error": "You can only update marks for your assigned courses."}), 403

    data = require_json_object(request.get_json(silent=True), {"max_marks", "obtained"})
    max_marks = (
        clean_float(data["max_marks"], "max_marks", min_val=0.0, max_val=1000.0, gt_min=True)
        if "max_marks" in data
        else mark.max_marks
    )
    obtained = (
        clean_float(data["obtained"], "obtained", min_val=0.0, max_val=max_marks)
        if "obtained" in data
        else mark.obtained
    )
    if obtained > max_marks:
        raise ValidationError(
            "Obtained marks cannot exceed maximum marks.",
            {"obtained": f"Must be <= {max_marks}."},
        )

    mark.max_marks = max_marks
    mark.obtained = obtained
    try:
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        return handle_integrity_error(exc, "Unable to update mark.")

    return jsonify({"message": "Mark updated successfully.", "mark": mark.to_dict()})
