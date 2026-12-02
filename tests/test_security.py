"""Security tests: SQL injection, CSRF enforcement, XSS rejection, and security headers."""

from sqlalchemy import func, select

from app.extensions import db
from app.models import Student
from tests.conftest import api_login, auth_headers

SQLI_PAYLOADS = [
    "' OR '1'='1",
    "'; DROP TABLE students; --",
    "' UNION SELECT username, password_hash FROM users --",
    "admin' --",
    "%') OR 1=1 --",
]


def test_sqli_payloads_in_all_search_endpoints(app, client, seeded_data):
    assert api_login(client, "admin", "Admin@123").status_code == 200
    with app.app_context():
        initial_count = db.session.execute(select(func.count(Student.id))).scalar_one()

    for payload in SQLI_PAYLOADS:
        r_stu = client.get("/api/v1/students", query_string={"q": payload})
        assert r_stu.status_code == 200
        assert r_stu.get_json()["total"] == 0

        r_fac = client.get("/api/v1/faculty", query_string={"q": payload})
        assert r_fac.status_code == 200
        assert r_fac.get_json()["total"] == 0

        r_crs = client.get("/api/v1/courses", query_string={"q": payload})
        assert r_crs.status_code == 200
        assert r_crs.get_json()["total"] == 0

        r_mrk = client.get("/api/v1/marks", query_string={"assessment": payload})
        assert r_mrk.status_code == 200
        assert r_mrk.get_json()["total"] == 0

    with app.app_context():
        assert db.session.execute(select(func.count(Student.id))).scalar_one() == initial_count


def test_csrf_enforced_on_state_changing_requests(client, seeded_data):
    assert api_login(client, "admin", "Admin@123").status_code == 200
    res = client.post(
        "/api/v1/students",
        json={
            "roll_no": "22JECRC888",
            "name": "No CSRF",
            "email": "nocsrf@demo.jecrc.edu",
            "department_id": seeded_data["cse_id"],
            "semester": 1,
            "phone": "9876543210",
        },
    )
    assert res.status_code == 400
    assert "csrf" in res.get_json()["error"].lower()


def test_security_headers_and_xss_input_rejection(client, seeded_data):
    res = client.get("/login")
    assert res.status_code == 200
    assert "default-src 'self'" in res.headers.get("Content-Security-Policy", "")
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"

    assert api_login(client, "admin", "Admin@123").status_code == 200
    xss_res = client.post(
        "/api/v1/students",
        json={
            "roll_no": "22JECRC889",
            "name": "<script>alert(1)</script>",
            "email": "xss@demo.jecrc.edu",
            "department_id": seeded_data["cse_id"],
            "semester": 1,
            "phone": "9876543210",
        },
        headers=auth_headers(client),
    )
    assert xss_res.status_code == 422
    assert "name" in xss_res.get_json()["fields"]
