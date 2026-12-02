"""Pagination, sorting, search scoping, and SQL report accuracy tests."""

from app.extensions import db
from app.models import Student
from tests.conftest import api_login


def test_pagination_sorting_and_scoping(app, client, seeded_data):
    with app.app_context():
        cse_id = seeded_data["cse_id"]
        extra = [
            Student(
                roll_no=f"22JECRC{100 + i:03d}",
                name=f"Batch Student {i:02d}",
                email=f"batch{i}@demo.jecrc.edu",
                department_id=cse_id,
                semester=5,
                phone=f"98765001{i:02d}",
            )
            for i in range(24)
        ]
        db.session.add_all(extra)
        db.session.commit()

    # Admin sees all 26 students across 2 pages (20 per page)
    assert api_login(client, "admin", "Admin@123").status_code == 200
    page1 = client.get("/api/v1/students?page=1&sort=roll_no&order=asc").get_json()
    page2 = client.get("/api/v1/students?page=2&sort=roll_no&order=asc").get_json()
    assert page1["total"] == 26
    assert len(page1["items"]) == 20
    assert len(page2["items"]) == 6
    assert page1["pages"] == 2

    # Teacher1 only sees students enrolled in CS301 (just stu1, NOT the 24 unenrolled students)
    assert api_login(client, "teacher1", "Teacher@123").status_code == 200
    t_list = client.get("/api/v1/students").get_json()
    assert t_list["total"] == 1
    assert t_list["items"][0]["roll_no"] == "22JECRC001"

    # Student1 only sees self
    assert api_login(client, "stu001", "Student@123").status_code == 200
    s_list = client.get("/api/v1/students").get_json()
    assert s_list["total"] == 1
    assert s_list["items"][0]["roll_no"] == "22JECRC001"


def test_student_report_card_calculations(client, seeded_data):
    assert api_login(client, "stu001", "Student@123").status_code == 200
    rep = client.get(f"/api/v1/reports/student/{seeded_data['stu1_id']}").get_json()
    assert rep["summary"]["overall_attendance_pct"] == 100.0
    assert rep["summary"]["cgpa"] == 9.0
    assert rep["courses"][0]["grade"] == "A+"
    assert rep["courses"][0]["below_threshold"] is False

    assert api_login(client, "stu002", "Student@123").status_code == 200
    rep2 = client.get(f"/api/v1/reports/student/{seeded_data['stu2_id']}").get_json()
    assert rep2["summary"]["overall_attendance_pct"] == 0.0
    assert rep2["courses"][0]["below_threshold"] is True
    assert rep2["courses"][0]["grade"] == "B+"
    assert rep2["summary"]["cgpa"] == 7.0
