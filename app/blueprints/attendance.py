"""Attendance REST API blueprint."""

from __future__ import annotations

from datetime import date as dt_date

from flask import Blueprint, jsonify, request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models import Attendance, Course, Enrollment, Student
from app.rbac import get_current_user, roles_required, teacher_owns_course
from app.validators import (
    ValidationError,
    clean_int,
    clean_past_or_today_date,
    handle_integrity_error,
    require_json_object,
)

attendance_bp = Blueprint("attendance", __name__, url_prefix="/api/v1/attendance")


@attendance_bp.get("")
@roles_required("admin", "teacher", "student")
def list_attendance():
    """List attendance records scoped strictly by user role."""
    user = get_current_user()
    page = clean_int(request.args.get("page", 1), "page", min_val=1, max_val=100000)
    per_page = clean_int(request.args.get("per_page", 20), "per_page", min_val=1, max_val=100)
    course_id_raw = request.args.get("course_id")
    student_id_raw = request.args.get("student_id")
    date_raw = request.args.get("date")

    stmt = (
        select(Attendance)
        .join(Enrollment, Attendance.enrollment_id == Enrollment.id)
        .join(Course, Enrollment.course_id == Course.id)
        .join(Student, Enrollment.student_id == Student.id)
        .options(
            joinedload(Attendance.enrollment).joinedload(Enrollment.student),
            joinedload(Attendance.enrollment).joinedload(Enrollment.course),
        )
    )

    if user.role == "teacher":
        stmt = stmt.where(Course.faculty_id == user.faculty_id)
    elif user.role == "student":
        stmt = stmt.where(Enrollment.student_id == user.student_id)

    if course_id_raw:
        course_id = clean_int(course_id_raw, "course_id", min_val=1, max_val=1000000)
        if user.role == "teacher" and not teacher_owns_course(user, course_id):
            return jsonify({"error": "You can only view attendance for your assigned courses."}), 403
        stmt = stmt.where(Enrollment.course_id == course_id)

    if student_id_raw:
        student_id = clean_int(student_id_raw, "student_id", min_val=1, max_val=1000000)
        if user.role == "student" and student_id != user.student_id:
            return jsonify({"error": "You may only view your own attendance records."}), 403
        stmt = stmt.where(Enrollment.student_id == student_id)

    if date_raw:
        target_date = clean_past_or_today_date(date_raw, "date")
        stmt = stmt.where(Attendance.date == target_date)

    count_stmt = select(func.count()).select_from(
        stmt.with_only_columns(Attendance.id).order_by(None).subquery()
    )
    total = db.session.execute(count_stmt).scalar_one()

    rows = (
        db.session.execute(
            stmt.order_by(Attendance.date.desc(), Student.roll_no.asc())
            .offset((page - 1) * per_page)
            .limit(per_page)
        )
        .scalars()
        .all()
    )

    items = [
        {
            "id": a.id,
            "enrollment_id": a.enrollment_id,
            "date": a.date.isoformat(),
            "status": a.status,
            "student_id": a.enrollment.student_id,
            "roll_no": a.enrollment.student.roll_no,
            "student_name": a.enrollment.student.name,
            "course_id": a.enrollment.course_id,
            "course_code": a.enrollment.course.code,
            "course_name": a.enrollment.course.name,
        }
        for a in rows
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


@attendance_bp.get("/sheet")
@roles_required("admin", "teacher")
def attendance_sheet():
    """Return all enrolled students for a course and date for bulk marking/editing."""
    user = get_current_user()
    course_id_raw = request.args.get("course_id")
    if not course_id_raw:
        raise ValidationError("course_id is required.", {"course_id": "Select a course."})
    course_id = clean_int(course_id_raw, "course_id", min_val=1, max_val=1000000)

    course = db.session.get(Course, course_id)
    if course is None:
        return jsonify({"error": "Course not found."}), 404
    if user.role == "teacher" and not teacher_owns_course(user, course_id):
        return jsonify({"error": "You can only manage attendance for your assigned courses."}), 403

    date_raw = request.args.get("date") or dt_date.today().isoformat()
    target_date = clean_past_or_today_date(date_raw, "date")

    att_sub = (
        select(Attendance.enrollment_id, Attendance.status)
        .where(Attendance.date == target_date)
        .subquery()
    )
    rows = db.session.execute(
        select(Enrollment.id, Student.id, Student.roll_no, Student.name, att_sub.c.status)
        .join(Student, Enrollment.student_id == Student.id)
        .outerjoin(att_sub, Enrollment.id == att_sub.c.enrollment_id)
        .where(Enrollment.course_id == course_id)
        .order_by(Student.roll_no.asc())
    ).all()

    items = [
        {
            "enrollment_id": enr_id,
            "student_id": stu_id,
            "roll_no": roll_no,
            "name": name,
            "status": status or "Present",
            "already_marked": status is not None,
        }
        for enr_id, stu_id, roll_no, name, status in rows
    ]
    return jsonify(
        {
            "course_id": course_id,
            "course_code": course.code,
            "course_name": course.name,
            "date": target_date.isoformat(),
            "items": items,
        }
    )


@attendance_bp.post("/bulk")
@roles_required("admin", "teacher")
def bulk_save_attendance():
    """Create or update attendance records for a course on a specific date."""
    user = get_current_user()
    data = require_json_object(request.get_json(silent=True), {"course_id", "date", "records"})

    course_id = clean_int(data.get("course_id"), "course_id", min_val=1, max_val=1000000)
    course = db.session.get(Course, course_id)
    if course is None:
        return jsonify({"error": "Course not found."}), 404
    if user.role == "teacher" and not teacher_owns_course(user, course_id):
        return jsonify({"error": "You can only mark attendance for your assigned courses."}), 403

    target_date = clean_past_or_today_date(data.get("date"), "date")

    records = data.get("records")
    if not isinstance(records, list) or len(records) == 0:
        raise ValidationError("Provide at least one attendance entry.", {"records": "Attendance list cannot be empty."})

    # Load valid enrollment IDs for this course once
    valid_enrollments = set(
        db.session.execute(select(Enrollment.id).where(Enrollment.course_id == course_id)).scalars().all()
    )

    normalized: dict[int, str] = {}
    for idx, entry in enumerate(records):
        entry_dict = require_json_object(entry, {"enrollment_id", "status"})
        enrollment_id = clean_int(
            entry_dict.get("enrollment_id"), f"records[{idx}].enrollment_id", min_val=1, max_val=10000000
        )
        if enrollment_id not in valid_enrollments:
            return (
                jsonify({"error": "Enrollment does not belong to the specified course."}),
                403,
            )
        status = entry_dict.get("status")
        if status not in ("Present", "Absent"):
            raise ValidationError(
                "Invalid attendance status.",
                {f"records[{idx}].status": "Status must be 'Present' or 'Absent'."},
            )
        normalized[enrollment_id] = status

    existing_records = {
        rec.enrollment_id: rec
        for rec in db.session.execute(
            select(Attendance).where(
                Attendance.enrollment_id.in_(normalized.keys()),
                Attendance.date == target_date,
            )
        )
        .scalars()
        .all()
    }

    updated = 0
    created = 0
    for enrollment_id, status in normalized.items():
        if enrollment_id in existing_records:
            existing_records[enrollment_id].status = status
            updated += 1
        else:
            db.session.add(
                Attendance(enrollment_id=enrollment_id, date=target_date, status=status)
            )
            created += 1

    try:
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        return handle_integrity_error(exc, "Unable to save attendance.")

    return jsonify(
        {
            "message": f"Attendance saved for {target_date.isoformat()} ({created} created, {updated} updated).",
            "created": created,
            "updated": updated,
        }
    )
