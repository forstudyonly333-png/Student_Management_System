"""SQL-aggregated reporting endpoints (Admin Overview, Course Summary, Student Report Card)."""

from __future__ import annotations

from flask import Blueprint, jsonify
from sqlalchemy import case, func, select
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models import Attendance, Course, Department, Enrollment, Faculty, Mark, Student
from app.rbac import get_current_user, roles_required, teacher_owns_course, teacher_teaches_student

reports_bp = Blueprint("reports", __name__, url_prefix="/api/v1/reports")

GRADING_SCALE = [
    (90.0, "O", 10),
    (80.0, "A+", 9),
    (70.0, "A", 8),
    (60.0, "B+", 7),
    (50.0, "B", 6),
    (45.0, "C", 5),
    (40.0, "P", 4),
    (0.0, "F", 0),
]


def compute_grade(percentage: float | None) -> tuple[str, int]:
    """Map percentage (0-100) to JECRC 10-point letter grade and grade points."""
    if percentage is None:
        return ("N/A", 0)
    for threshold, letter, points in GRADING_SCALE:
        if percentage >= threshold:
            return (letter, points)
    return ("F", 0)


@reports_bp.get("/admin-overview")
@roles_required("admin")
def admin_overview():
    """Return high-level institutional counts and department breakdown using SQL GROUP BY."""
    total_students = db.session.execute(select(func.count(Student.id))).scalar_one()
    total_faculty = db.session.execute(select(func.count(Faculty.id))).scalar_one()
    total_courses = db.session.execute(select(func.count(Course.id))).scalar_one()
    total_enrollments = db.session.execute(select(func.count(Enrollment.id))).scalar_one()

    att_totals = db.session.execute(
        select(
            func.count(Attendance.id),
            func.coalesce(func.sum(case((Attendance.status == "Present", 1), else_=0)), 0),
        )
    ).one()
    total_att, present_att = att_totals
    overall_att_pct = round((present_att / total_att) * 100.0, 1) if total_att else 0.0

    stu_counts_sub = (
        select(Student.department_id, func.count(Student.id).label("student_count"))
        .group_by(Student.department_id)
        .subquery()
    )
    fac_counts_sub = (
        select(Faculty.department_id, func.count(Faculty.id).label("faculty_count"))
        .group_by(Faculty.department_id)
        .subquery()
    )
    dept_rows = db.session.execute(
        select(
            Department.id,
            Department.name,
            func.coalesce(stu_counts_sub.c.student_count, 0),
            func.coalesce(fac_counts_sub.c.faculty_count, 0),
        )
        .outerjoin(stu_counts_sub, Department.id == stu_counts_sub.c.department_id)
        .outerjoin(fac_counts_sub, Department.id == fac_counts_sub.c.department_id)
        .order_by(Department.name.asc())
    ).all()

    sem_rows = db.session.execute(
        select(Student.semester, func.count(Student.id))
        .group_by(Student.semester)
        .order_by(Student.semester.asc())
    ).all()

    return jsonify(
        {
            "counts": {
                "students": int(total_students),
                "faculty": int(total_faculty),
                "courses": int(total_courses),
                "enrollments": int(total_enrollments),
                "overall_attendance_pct": overall_att_pct,
            },
            "department_breakdown": [
                {
                    "department_id": dept_id,
                    "department_name": dept_name,
                    "student_count": int(s_count),
                    "faculty_count": int(f_count),
                }
                for dept_id, dept_name, s_count, f_count in dept_rows
            ],
            "semester_breakdown": [
                {"semester": int(sem), "student_count": int(cnt)} for sem, cnt in sem_rows
            ],
        }
    )


@reports_bp.get("/course/<int:course_id>")
@roles_required("admin", "teacher")
def course_summary(course_id: int):
    """Return SQL-aggregated attendance and marks summary for a course."""
    user = get_current_user()
    course = db.session.execute(
        select(Course)
        .options(joinedload(Course.faculty).joinedload(Faculty.department))
        .where(Course.id == course_id)
    ).scalar_one_or_none()
    if course is None:
        return jsonify({"error": "Course not found."}), 404

    if user.role == "teacher" and not teacher_owns_course(user, course_id):
        return jsonify({"error": "You can only view reports for your assigned courses."}), 403

    att_sub = (
        select(
            Attendance.enrollment_id.label("enrollment_id"),
            func.count(Attendance.id).label("total_classes"),
            func.coalesce(func.sum(case((Attendance.status == "Present", 1), else_=0)), 0).label(
                "present_classes"
            ),
        )
        .group_by(Attendance.enrollment_id)
        .subquery()
    )

    marks_sub = (
        select(
            Mark.enrollment_id.label("enrollment_id"),
            func.coalesce(func.sum(Mark.obtained), 0.0).label("total_obtained"),
            func.coalesce(func.sum(Mark.max_marks), 0.0).label("total_max"),
        )
        .group_by(Mark.enrollment_id)
        .subquery()
    )

    rows = db.session.execute(
        select(
            Enrollment.id,
            Student.id,
            Student.roll_no,
            Student.name,
            Department.name,
            Student.semester,
            func.coalesce(att_sub.c.total_classes, 0),
            func.coalesce(att_sub.c.present_classes, 0),
            func.coalesce(marks_sub.c.total_obtained, 0.0),
            func.coalesce(marks_sub.c.total_max, 0.0),
        )
        .join(Student, Enrollment.student_id == Student.id)
        .join(Department, Student.department_id == Department.id)
        .outerjoin(att_sub, Enrollment.id == att_sub.c.enrollment_id)
        .outerjoin(marks_sub, Enrollment.id == marks_sub.c.enrollment_id)
        .where(Enrollment.course_id == course_id)
        .order_by(Student.roll_no.asc())
    ).all()

    students_summary = []
    att_pcts = []
    marks_pcts = []
    low_att_count = 0

    for (
        enr_id,
        stu_id,
        roll_no,
        name,
        dept_name,
        semester,
        total_classes,
        present_classes,
        total_obtained,
        total_max,
    ) in rows:
        att_pct = round((present_classes / total_classes) * 100.0, 1) if total_classes > 0 else None
        marks_pct = round((total_obtained / total_max) * 100.0, 1) if total_max > 0 else None
        below_threshold = att_pct is not None and att_pct < 75.0
        if att_pct is not None:
            att_pcts.append(att_pct)
        if below_threshold:
            low_att_count += 1
        if marks_pct is not None:
            marks_pcts.append(marks_pct)
        grade, points = compute_grade(marks_pct)

        students_summary.append(
            {
                "enrollment_id": enr_id,
                "student_id": stu_id,
                "roll_no": roll_no,
                "name": name,
                "department_name": dept_name,
                "semester": semester,
                "total_classes": int(total_classes),
                "present_classes": int(present_classes),
                "attendance_pct": att_pct,
                "below_threshold": below_threshold,
                "total_obtained": round(float(total_obtained), 2),
                "total_max": round(float(total_max), 2),
                "marks_pct": marks_pct,
                "grade": grade,
                "grade_points": points,
            }
        )

    return jsonify(
        {
            "course": course.to_dict(),
            "summary": {
                "enrolled_count": len(students_summary),
                "avg_attendance_pct": round(sum(att_pcts) / len(att_pcts), 1) if att_pcts else 0.0,
                "avg_marks_pct": round(sum(marks_pcts) / len(marks_pcts), 1) if marks_pcts else 0.0,
                "low_attendance_count": low_att_count,
            },
            "students": students_summary,
        }
    )


@reports_bp.get("/student/<int:student_id>")
@roles_required("admin", "teacher", "student")
def student_report_card(student_id: int):
    """Return a student's academic report card with attendance %, marks, grades, and CGPA."""
    user = get_current_user()
    if user.role == "student" and user.student_id != student_id:
        return jsonify({"error": "You may only view your own academic report."}), 403
    if user.role == "teacher" and not teacher_teaches_student(user, student_id):
        return jsonify({"error": "You can only view reports for students enrolled in your courses."}), 403

    student = db.session.execute(
        select(Student).options(joinedload(Student.department)).where(Student.id == student_id)
    ).scalar_one_or_none()
    if student is None:
        return jsonify({"error": "Student not found."}), 404

    att_sub = (
        select(
            Attendance.enrollment_id.label("enrollment_id"),
            func.count(Attendance.id).label("total_classes"),
            func.coalesce(func.sum(case((Attendance.status == "Present", 1), else_=0)), 0).label(
                "present_classes"
            ),
        )
        .group_by(Attendance.enrollment_id)
        .subquery()
    )

    marks_sub = (
        select(
            Mark.enrollment_id.label("enrollment_id"),
            func.coalesce(func.sum(Mark.obtained), 0.0).label("total_obtained"),
            func.coalesce(func.sum(Mark.max_marks), 0.0).label("total_max"),
        )
        .group_by(Mark.enrollment_id)
        .subquery()
    )

    stmt = (
        select(
            Enrollment.id,
            Course.id,
            Course.code,
            Course.name,
            Course.credits,
            Course.semester,
            Faculty.name,
            func.coalesce(att_sub.c.total_classes, 0),
            func.coalesce(att_sub.c.present_classes, 0),
            func.coalesce(marks_sub.c.total_obtained, 0.0),
            func.coalesce(marks_sub.c.total_max, 0.0),
        )
        .join(Course, Enrollment.course_id == Course.id)
        .join(Faculty, Course.faculty_id == Faculty.id)
        .outerjoin(att_sub, Enrollment.id == att_sub.c.enrollment_id)
        .outerjoin(marks_sub, Enrollment.id == marks_sub.c.enrollment_id)
        .where(Enrollment.student_id == student_id)
        .order_by(Course.semester.asc(), Course.code.asc())
    )

    if user.role == "teacher":
        # Teachers only view courses assigned to them
        stmt = stmt.where(Course.faculty_id == user.faculty_id)

    course_rows = db.session.execute(stmt).all()
    enrollment_ids = [row[0] for row in course_rows]

    marks_by_enrollment: dict[int, list[dict]] = {eid: [] for eid in enrollment_ids}
    if enrollment_ids:
        mark_rows = (
            db.session.execute(
                select(Mark)
                .where(Mark.enrollment_id.in_(enrollment_ids))
                .order_by(Mark.assessment.asc())
            )
            .scalars()
            .all()
        )
        for m in mark_rows:
            marks_by_enrollment[m.enrollment_id].append(
                {
                    "id": m.id,
                    "assessment": m.assessment,
                    "max_marks": m.max_marks,
                    "obtained": m.obtained,
                }
            )

    courses_report = []
    grand_obtained = 0.0
    grand_max = 0.0
    weighted_points = 0.0
    graded_credits = 0
    total_classes_all = 0
    present_classes_all = 0

    for (
        enr_id,
        course_id,
        code,
        course_name,
        credits,
        semester,
        faculty_name,
        total_classes,
        present_classes,
        total_obtained,
        total_max,
    ) in course_rows:
        att_pct = round((present_classes / total_classes) * 100.0, 1) if total_classes > 0 else None
        marks_pct = round((total_obtained / total_max) * 100.0, 1) if total_max > 0 else None
        grade, grade_points = compute_grade(marks_pct)

        total_classes_all += int(total_classes)
        present_classes_all += int(present_classes)
        grand_obtained += float(total_obtained)
        grand_max += float(total_max)

        if marks_pct is not None:
            weighted_points += grade_points * credits
            graded_credits += credits

        courses_report.append(
            {
                "enrollment_id": enr_id,
                "course_id": course_id,
                "code": code,
                "name": course_name,
                "credits": credits,
                "semester": semester,
                "faculty_name": faculty_name,
                "total_classes": int(total_classes),
                "present_classes": int(present_classes),
                "attendance_pct": att_pct,
                "below_threshold": att_pct is not None and att_pct < 75.0,
                "assessments": marks_by_enrollment.get(enr_id, []),
                "total_obtained": round(float(total_obtained), 2),
                "total_max": round(float(total_max), 2),
                "marks_pct": marks_pct,
                "grade": grade,
                "grade_points": grade_points,
            }
        )

    overall_pct = round((grand_obtained / grand_max) * 100.0, 2) if grand_max > 0 else 0.0
    cgpa = round(weighted_points / graded_credits, 2) if graded_credits > 0 else 0.0
    overall_att_pct = (
        round((present_classes_all / total_classes_all) * 100.0, 1)
        if total_classes_all > 0
        else 0.0
    )

    return jsonify(
        {
            "student": student.to_dict(),
            "courses": courses_report,
            "summary": {
                "total_courses": len(courses_report),
                "overall_attendance_pct": overall_att_pct,
                "overall_percentage": overall_pct,
                "cgpa": cgpa,
                "total_credits": sum(c["credits"] for c in courses_report),
            },
            "grading_scale": [
                {"min_pct": min_p, "grade": g, "points": pts} for min_p, g, pts in GRADING_SCALE
            ],
        }
    )
