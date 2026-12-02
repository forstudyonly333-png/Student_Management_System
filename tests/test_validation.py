"""Server-side validation and IntegrityError handling tests."""

from datetime import date, timedelta

from tests.conftest import api_login, auth_headers


def test_validation_rejects_bad_email_roll_and_unexpected_fields(client, seeded_data):
    assert api_login(client, "admin", "Admin@123").status_code == 200
    headers = auth_headers(client)

    bad_email = client.post(
        "/api/v1/students",
        json={
            "roll_no": "22JECRC100",
            "name": "Test Student",
            "email": "not-an-email",
            "department_id": seeded_data["cse_id"],
            "semester": 2,
            "phone": "9876543210",
        },
        headers=headers,
    )
    assert bad_email.status_code == 422
    assert "email" in bad_email.get_json()["fields"]

    bad_roll = client.post(
        "/api/v1/students",
        json={
            "roll_no": "12",
            "name": "Test Student",
            "email": "valid100@demo.jecrc.edu",
            "department_id": seeded_data["cse_id"],
            "semester": 2,
            "phone": "9876543210",
        },
        headers=headers,
    )
    assert bad_roll.status_code == 422
    assert "roll_no" in bad_roll.get_json()["fields"]

    unexpected = client.post(
        "/api/v1/students",
        json={
            "roll_no": "22JECRC101",
            "name": "Test Student",
            "email": "valid101@demo.jecrc.edu",
            "department_id": seeded_data["cse_id"],
            "semester": 2,
            "phone": "9876543210",
            "is_admin": True,
        },
        headers=headers,
    )
    assert unexpected.status_code == 400


def test_duplicate_roll_and_duplicate_enrollment_return_409(client, seeded_data):
    assert api_login(client, "admin", "Admin@123").status_code == 200
    headers = auth_headers(client)

    dup_roll = client.post(
        "/api/v1/students",
        json={
            "roll_no": "22JECRC001",
            "name": "Duplicate Roll",
            "email": "unique@demo.jecrc.edu",
            "department_id": seeded_data["cse_id"],
            "semester": 5,
            "phone": "9876543210",
        },
        headers=headers,
    )
    assert dup_roll.status_code == 409
    assert "roll" in dup_roll.get_json()["error"].lower()

    dup_enr = client.post(
        f"/api/v1/courses/{seeded_data['c1_id']}/enrollments",
        json={"student_id": seeded_data["stu1_id"]},
        headers=headers,
    )
    assert dup_enr.status_code == 409
    assert "already enrolled" in dup_enr.get_json()["error"].lower()


def test_marks_above_max_and_future_attendance_rejected(client, seeded_data):
    assert api_login(client, "teacher1", "Teacher@123").status_code == 200
    headers = auth_headers(client)
    c1_id = seeded_data["c1_id"]
    e1_id = seeded_data["e1_id"]

    bad_marks = client.post(
        "/api/v1/marks/bulk",
        json={
            "course_id": c1_id,
            "assessment": "Quiz 1",
            "max_marks": 20,
            "records": [{"enrollment_id": e1_id, "obtained": 25}],
        },
        headers=headers,
    )
    assert bad_marks.status_code == 422

    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    future_att = client.post(
        "/api/v1/attendance/bulk",
        json={
            "course_id": c1_id,
            "date": tomorrow,
            "records": [{"enrollment_id": e1_id, "status": "Present"}],
        },
        headers=headers,
    )
    assert future_att.status_code == 422
    assert "future" in future_att.get_json()["fields"]["date"].lower()
