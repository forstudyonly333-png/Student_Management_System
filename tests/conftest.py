"""Pytest fixtures for JECRC Student Management System."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app import create_app
from app.extensions import db
from app.models import Attendance, Course, Department, Enrollment, Faculty, Mark, Student, User


@pytest.fixture()
def app():
    """Create a fresh Flask app configured with an isolated database per test."""
    application = create_app("testing")
    with application.app_context():
        db.create_all()
    yield application
    with application.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def get_csrf_token(client) -> str:
    res = client.get("/api/v1/auth/csrf")
    assert res.status_code == 200
    return res.get_json()["csrf_token"]


def api_login(client, username: str, password: str):
    token = get_csrf_token(client)
    return client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
        headers={"X-CSRFToken": token},
    )


def auth_headers(client) -> dict[str, str]:
    return {"X-CSRFToken": get_csrf_token(client)}


@pytest.fixture()
def seeded_data(app):
    """Populate a minimal multi-role dataset for auth, RBAC, and validation tests."""
    with app.app_context():
        cse = Department(name="CSE")
        ece = Department(name="ECE")
        db.session.add_all([cse, ece])
        db.session.flush()

        admin = User(username="admin", role="admin", is_active=True)
        admin.set_password("Admin@123")

        fac1 = Faculty(
            employee_id="FAC101",
            name="Dr. Rajesh Sharma",
            email="rajesh@demo.jecrc.edu",
            department_id=cse.id,
        )
        fac2 = Faculty(
            employee_id="FAC102",
            name="Prof. Sunita Rathore",
            email="sunita@demo.jecrc.edu",
            department_id=ece.id,
        )
        db.session.add_all([admin, fac1, fac2])
        db.session.flush()

        t1 = User(username="teacher1", role="teacher", faculty_id=fac1.id, is_active=True)
        t1.set_password("Teacher@123")
        t2 = User(username="teacher2", role="teacher", faculty_id=fac2.id, is_active=True)
        t2.set_password("Teacher@123")

        stu1 = Student(
            roll_no="22JECRC001",
            name="Aarav Verma",
            email="aarav@demo.jecrc.edu",
            department_id=cse.id,
            semester=5,
            phone="9876543210",
        )
        stu2 = Student(
            roll_no="22JECRC002",
            name="Diya Patel",
            email="diya@demo.jecrc.edu",
            department_id=ece.id,
            semester=3,
            phone="9876543211",
        )
        db.session.add_all([t1, t2, stu1, stu2])
        db.session.flush()

        u1 = User(username="stu001", role="student", student_id=stu1.id, is_active=True)
        u1.set_password("Student@123")
        u2 = User(username="stu002", role="student", student_id=stu2.id, is_active=True)
        u2.set_password("Student@123")

        c1 = Course(code="CS301", name="DBMS", credits=4, semester=5, faculty_id=fac1.id)
        c2 = Course(code="EC201", name="Digital Logic", credits=4, semester=3, faculty_id=fac2.id)
        db.session.add_all([u1, u2, c1, c2])
        db.session.flush()

        e1 = Enrollment(student_id=stu1.id, course_id=c1.id)
        e2 = Enrollment(student_id=stu2.id, course_id=c2.id)
        db.session.add_all([e1, e2])
        db.session.flush()

        yesterday = date.today() - timedelta(days=1)
        a1 = Attendance(enrollment_id=e1.id, date=yesterday, status="Present")
        a2 = Attendance(enrollment_id=e2.id, date=yesterday, status="Absent")
        m1 = Mark(enrollment_id=e1.id, assessment="Mid-Term 1", max_marks=30.0, obtained=25.0)
        m2 = Mark(enrollment_id=e2.id, assessment="Mid-Term 1", max_marks=30.0, obtained=18.0)
        db.session.add_all([a1, a2, m1, m2])
        db.session.commit()

        return {
            "cse_id": cse.id,
            "ece_id": ece.id,
            "fac1_id": fac1.id,
            "fac2_id": fac2.id,
            "stu1_id": stu1.id,
            "stu2_id": stu2.id,
            "c1_id": c1.id,
            "c2_id": c2.id,
            "e1_id": e1.id,
            "e2_id": e2.id,
            "m1_id": m1.id,
            "m2_id": m2.id,
        }
