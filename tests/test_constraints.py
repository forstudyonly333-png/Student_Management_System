"""Database-level CHECK, UNIQUE, and ON DELETE constraint verification."""

from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Attendance, Course, Enrollment, Faculty, Mark, Student, User


def test_student_semester_check_constraint(app, seeded_data):
    with app.app_context():
        bad = Student(
            roll_no="22JECRC901",
            name="Invalid Sem",
            email="badsem@demo.jecrc.edu",
            department_id=seeded_data["cse_id"],
            semester=9,
            phone="9876543210",
        )
        db.session.add(bad)
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_user_role_entity_check_constraint(app, seeded_data):
    with app.app_context():
        u1 = User(username="broken_stu", role="student", student_id=None, faculty_id=None)
        u1.set_password("Test@123")
        db.session.add(u1)
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()

        u2 = User(
            username="broken_admin",
            role="admin",
            student_id=seeded_data["stu1_id"],
            faculty_id=None,
        )
        u2.set_password("Test@123")
        db.session.add(u2)
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_course_credits_and_attendance_status_and_marks_check(app, seeded_data):
    with app.app_context():
        c_bad = Course(
            code="CS999",
            name="Zero Credits",
            credits=0,
            semester=1,
            faculty_id=seeded_data["fac1_id"],
        )
        db.session.add(c_bad)
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()

        a_bad = Attendance(
            enrollment_id=seeded_data["e1_id"],
            date=date.today(),
            status="Late",
        )
        db.session.add(a_bad)
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()

        m_bad = Mark(
            enrollment_id=seeded_data["e1_id"],
            assessment="End-Term",
            max_marks=50.0,
            obtained=55.0,
        )
        db.session.add(m_bad)
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_unique_and_fk_restrict_cascade_rules(app, seeded_data):
    with app.app_context():
        dup = Enrollment(student_id=seeded_data["stu1_id"], course_id=seeded_data["c1_id"])
        db.session.add(dup)
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()

        fac1 = db.session.get(Faculty, seeded_data["fac1_id"])
        db.session.delete(fac1)
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()

        stu1 = db.session.get(Student, seeded_data["stu1_id"])
        db.session.delete(stu1)
        db.session.commit()
        assert db.session.query(Enrollment).filter_by(student_id=seeded_data["stu1_id"]).count() == 0
