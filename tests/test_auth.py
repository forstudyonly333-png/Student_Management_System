"""Authentication, password hashing, cookie flags, logout, and rate-limit tests."""

from sqlalchemy import select

from app.extensions import db
from app.models import User
from tests.conftest import api_login, auth_headers


def test_passwords_are_hashed_in_db(app, seeded_data):
    with app.app_context():
        user = db.session.execute(select(User).where(User.username == "admin")).scalar_one()
        assert user.password_hash != "Admin@123"
        assert user.password_hash.startswith(("scrypt:", "pbkdf2:"))
        assert user.check_password("Admin@123")
        assert not user.check_password("WrongPass")


def test_role_based_login_redirects_and_cookie_flags(client, seeded_data):
    expected = [
        ("admin", "Admin@123", "/admin"),
        ("teacher1", "Teacher@123", "/teacher"),
        ("stu001", "Student@123", "/student"),
    ]
    for username, password, redirect_url in expected:
        res = api_login(client, username, password)
        assert res.status_code == 200
        data = res.get_json()
        assert data["redirect_url"] == redirect_url
        assert data["user"]["username"] == username

        set_cookie_headers = res.headers.getlist("Set-Cookie")
        session_cookie = next((c for c in set_cookie_headers if "session=" in c), "")
        assert "HttpOnly" in session_cookie
        assert "SameSite=Lax" in session_cookie

        logout_res = client.post("/api/v1/auth/logout", headers=auth_headers(client))
        assert logout_res.status_code == 200
        assert client.get("/api/v1/auth/me").status_code == 401


def test_bad_login_returns_generic_401(client, seeded_data):
    res_wrong_pass = api_login(client, "admin", "NotThePassword")
    res_unknown_user = api_login(client, "nonexistent_user", "NotThePassword")
    assert res_wrong_pass.status_code == 401
    assert res_unknown_user.status_code == 401
    assert res_wrong_pass.get_json()["error"] == res_unknown_user.get_json()["error"]


def test_login_rate_limiting_blocks_after_5_attempts(client, seeded_data):
    for _ in range(5):
        res = api_login(client, "admin", "WrongPassword")
        assert res.status_code == 401
    res_6th = api_login(client, "admin", "WrongPassword")
    assert res_6th.status_code == 429
