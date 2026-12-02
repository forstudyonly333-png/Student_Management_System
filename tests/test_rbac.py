"""Comprehensive RBAC matrix and horizontal privilege escalation tests."""

from datetime import date, timedelta

from tests.conftest import api_login, auth_headers


def test_unauthenticated_requests_return_401_json(client, seeded_data):
    endpoints = [
        ("GET", "/api/v1/students"),
        ("GET", "/api/v1/faculty"),
        ("GET", "/api/v1/courses"),
        ("GET", "/api/v1/attendance"),
        ("GET", "/api/v1/marks"),
        ("GET", "/api/v1/reports/admin-overview"),
        ("GET", f"/api/v1/reports/student/{seeded_data['stu1_id']}"),
    ]
    for method, path in endpoints:
        res = client.open(path, method=method)
        assert res.status_code == 401
        assert "error" in res.get_json()


def test_student_permissions_and_horizontal_isolation(client, seeded_data):
    assert api_login(client, "stu001", "Student@123").status_code == 200
    stu1_id = seeded_data["stu1_id"]
    stu2_id = seeded_data["stu2_id"]
    c1_id = seeded_data["c1_id"]
    c2_id = seeded_data["c2_id"]
    headers = auth_headers(client)

    # Allowed own data
    assert client.get(f"/api/v1/students/{stu1_id}").status_code == 200
    assert client.get(f"/api/v1/reports/student/{stu1_id}").status_code == 200
    assert client.get(f"/api/v1/courses/{c1_id}").status_code == 200

    # Horizontal escalation blocked (403)
    assert client.get(f"/api/v1/students/{stu2_id}").status_code == 403
    assert client.get(f"/api/v1/reports/student/{stu2_id}").status_code == 403
    assert client.get(f"/api/v1/courses/{c2_id}").status_code == 403
    assert client.get(f"/api/v1/attendance?student_id={stu2_id}").status_code == 403
    assert client.get(f"/api/v1/marks?student_id={stu2_id}").status_code == 403

    # Vertical escalation blocked (403)
    assert client.get("/api/v1/faculty").status_code == 403
    assert client.get("/api/v1/reports/admin-overview").status_code == 403
    assert (
        client.post(
            "/api/v1/students",
            json={
                "roll_no": "22JECRC999",
                "name": "Hack Student",
                "email": "hack@demo.jecrc.edu",
                "department_id": seeded_data["cse_id"],
                "semester": 1,
                "phone": "9876500000",
            },
            headers=headers,
        ).status_code
        == 403
    )
    assert client.post("/api/v1/attendance/bulk", json={}, headers=headers).status_code == 403
    assert client.post("/api/v1/marks/bulk", json={}, headers=headers).status_code == 403


def test_teacher_permissions_and_course_isolation(client, seeded_data):
    assert api_login(client, "teacher1", "Teacher@123").status_code == 200
    headers = auth_headers(client)
    c1_id = seeded_data["c1_id"]
    c2_id = seeded_data["c2_id"]
    e1_id = seeded_data["e1_id"]
    e2_id = seeded_data["e2_id"]
    stu1_id = seeded_data["stu1_id"]
    stu2_id = seeded_data["stu2_id"]
    yesterday = (date.today() - timedelta(days=1)).isoformat()

    # Own course & enrolled student allowed
    assert client.get(f"/api/v1/courses/{c1_id}").status_code == 200
    assert client.get(f"/api/v1/courses/{c1_id}/enrollments").status_code == 200
    assert client.get(f"/api/v1/reports/course/{c1_id}").status_code == 200
    assert client.get(f"/api/v1/students/{stu1_id}").status_code == 200

    # Save attendance & marks on own course allowed
    att_res = client.post(
        "/api/v1/attendance/bulk",
        json={"course_id": c1_id, "date": yesterday, "records": [{"enrollment_id": e1_id, "status": "Absent"}]},
        headers=headers,
    )
    assert att_res.status_code == 200

    mrk_res = client.post(
        "/api/v1/marks/bulk",
        json={
            "course_id": c1_id,
            "assessment": "Mid-Term 2",
            "max_marks": 30,
            "records": [{"enrollment_id": e1_id, "obtained": 28}],
        },
        headers=headers,
    )
    assert mrk_res.status_code == 200

    # Other teacher's course & student blocked (403)
    assert client.get(f"/api/v1/courses/{c2_id}").status_code == 403
    assert client.get(f"/api/v1/courses/{c2_id}/enrollments").status_code == 403
    assert client.get(f"/api/v1/reports/course/{c2_id}").status_code == 403
    assert client.get(f"/api/v1/students/{stu2_id}").status_code == 403
    assert client.get(f"/api/v1/reports/student/{stu2_id}").status_code == 403
    assert (
        client.post(
            "/api/v1/attendance/bulk",
            json={"course_id": c2_id, "date": yesterday, "records": [{"enrollment_id": e2_id, "status": "Present"}]},
            headers=headers,
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/marks/bulk",
            json={
                "course_id": c2_id,
                "assessment": "Mid-Term 1",
                "max_marks": 30,
                "records": [{"enrollment_id": e2_id, "obtained": 20}],
            },
            headers=headers,
        ).status_code
        == 403
    )
    assert (
        client.put(
            f"/api/v1/marks/{seeded_data['m2_id']}",
            json={"obtained": 29},
            headers=headers,
        ).status_code
        == 403
    )

    # Admin-only endpoints blocked for teachers (403)
    assert client.get("/api/v1/faculty").status_code == 403
    assert client.get("/api/v1/reports/admin-overview").status_code == 403
    assert client.delete(f"/api/v1/courses/{c1_id}", headers=headers).status_code == 403


def test_admin_crud_and_referenced_delete_message(client, seeded_data):
    assert api_login(client, "admin", "Admin@123").status_code == 200
    headers = auth_headers(client)

    # Create, update, delete student
    create_res = client.post(
        "/api/v1/students",
        json={
            "roll_no": "22JECRC777",
            "name": "Karan Mehta",
            "email": "karan777@demo.jecrc.edu",
            "department_id": seeded_data["cse_id"],
            "semester": 4,
            "phone": "9988776655",
        },
        headers=headers,
    )
    assert create_res.status_code == 201
    new_stu_id = create_res.get_json()["student"]["id"]

    upd_res = client.put(
        f"/api/v1/students/{new_stu_id}",
        json={"semester": 5},
        headers=headers,
    )
    assert upd_res.status_code == 200
    assert upd_res.get_json()["student"]["semester"] == 5

    del_res = client.delete(f"/api/v1/students/{new_stu_id}", headers=headers)
    assert del_res.status_code == 200

    # Deleting referenced faculty or course returns friendly 409 (not 500)
    del_fac = client.delete(f"/api/v1/faculty/{seeded_data['fac1_id']}", headers=headers)
    assert del_fac.status_code == 409
    assert "assigned" in del_fac.get_json()["error"].lower()

    del_crs = client.delete(f"/api/v1/courses/{seeded_data['c1_id']}", headers=headers)
    assert del_crs.status_code == 409
    assert "enrolled" in del_crs.get_json()["error"].lower()
