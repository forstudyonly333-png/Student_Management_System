"""Performance verification script for JECRC Student Management System.

Verifies that every dashboard and search/filter endpoint responds in <= 3.0s
against a seeded database (>= 500 students, 20 courses, 10,000+ attendance records).

Usage:
    python tests/perf_check.py
    python tests/perf_check.py --base-url http://127.0.0.1:5000
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

TARGET_SECONDS = 3.0


class HttpSession:
    """Zero-dependency HTTP session with cookie and CSRF handling."""

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.csrf_token = ""

    def get_json(self, path: str) -> tuple[int, dict, float]:
        t0 = time.perf_counter()
        req = urllib.request.Request(f"{self.base_url}{path}", method="GET")
        try:
            with self.opener.open(req, timeout=10) as resp:
                elapsed = time.perf_counter() - t0
                data = json.loads(resp.read().decode("utf-8"))
                return resp.status, data, elapsed
        except urllib.error.HTTPError as exc:
            elapsed = time.perf_counter() - t0
            return exc.code, {}, elapsed

    def post_json(self, path: str, payload: dict) -> tuple[int, dict, float]:
        if not self.csrf_token:
            _, csrf_data, _ = self.get_json("/api/v1/auth/csrf")
            self.csrf_token = csrf_data.get("csrf_token", "")

        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "X-CSRFToken": self.csrf_token,
            },
        )
        t0 = time.perf_counter()
        try:
            with self.opener.open(req, timeout=10) as resp:
                elapsed = time.perf_counter() - t0
                data = json.loads(resp.read().decode("utf-8"))
                if "csrf_token" in data:
                    self.csrf_token = data["csrf_token"]
                return resp.status, data, elapsed
        except urllib.error.HTTPError as exc:
            elapsed = time.perf_counter() - t0
            return exc.code, {}, elapsed


def run_against_flask_test_client() -> list[tuple[str, int, float, bool]]:
    """Run performance checks directly via Flask test_client when no URL is given."""
    from app import create_app

    app = create_app()
    results: list[tuple[str, int, float, bool]] = []

    def measure(client, name: str, path: str):
        t0 = time.perf_counter()
        res = client.get(path)
        elapsed = time.perf_counter() - t0
        ok = res.status_code == 200 and elapsed <= TARGET_SECONDS
        results.append((name, res.status_code, elapsed, ok))
        return res.get_json() if res.is_json else {}

    def login(client, username: str, password: str):
        csrf_res = client.get("/api/v1/auth/csrf")
        token = csrf_res.get_json()["csrf_token"]
        res = client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": password},
            headers={"X-CSRFToken": token},
        )
        if res.status_code != 200:
            raise RuntimeError(f"Login failed for {username}: {res.status_code} {res.get_json()}")

    # Admin checks
    c_admin = app.test_client()
    login(c_admin, "admin", "Admin@123")
    measure(c_admin, "Admin Overview Dashboard", "/api/v1/reports/admin-overview")
    stu_data = measure(c_admin, "Admin Students List (p1)", "/api/v1/students?page=1&per_page=20")
    measure(c_admin, "Admin Students Search (q+dept+sem)", "/api/v1/students?q=Aarav&department_id=1&semester=1")
    measure(c_admin, "Admin Faculty List", "/api/v1/faculty?page=1&per_page=20")
    crs_data = measure(c_admin, "Admin Courses List + Counts", "/api/v1/courses?page=1&per_page=20")
    if stu_data.get("items"):
        sid = stu_data["items"][0]["id"]
        measure(c_admin, "Admin Student Report Card", f"/api/v1/reports/student/{sid}")

    # Teacher checks
    c_teacher = app.test_client()
    login(c_teacher, "teacher1", "Teacher@123")
    t_courses = measure(c_teacher, "Teacher My Courses", "/api/v1/courses")
    measure(c_teacher, "Teacher My Students Search", "/api/v1/students?q=22JECRC")
    if t_courses.get("items"):
        cid = t_courses["items"][0]["id"]
        measure(c_teacher, "Teacher Attendance Sheet", f"/api/v1/attendance/sheet?course_id={cid}")
        measure(c_teacher, "Teacher Course Summary", f"/api/v1/reports/course/{cid}")

    # Student checks
    c_student = app.test_client()
    login(c_student, "stu001", "Student@123")
    me = measure(c_student, "Student Auth Profile", "/api/v1/auth/me")
    measure(c_student, "Student My Courses", "/api/v1/courses")
    if me.get("user", {}).get("student_id"):
        sid = me["user"]["student_id"]
        measure(c_student, "Student Report Card", f"/api/v1/reports/student/{sid}")

    return results


def run_against_live_server(base_url: str) -> list[tuple[str, int, float, bool]]:
    results: list[tuple[str, int, float, bool]] = []

    def measure(sess: HttpSession, name: str, path: str) -> dict:
        status, data, elapsed = sess.get_json(path)
        ok = status == 200 and elapsed <= TARGET_SECONDS
        results.append((name, status, elapsed, ok))
        return data

    def login(username: str, password: str) -> HttpSession:
        sess = HttpSession(base_url)
        status, _, _ = sess.post_json("/api/v1/auth/login", {"username": username, "password": password})
        if status != 200:
            raise RuntimeError(f"Login failed for {username} ({status})")
        return sess

    s_admin = login("admin", "Admin@123")
    measure(s_admin, "Admin Overview Dashboard", "/api/v1/reports/admin-overview")
    stu_data = measure(s_admin, "Admin Students List (p1)", "/api/v1/students?page=1&per_page=20")
    measure(s_admin, "Admin Students Search (q+dept+sem)", "/api/v1/students?q=Aarav&department_id=1&semester=1")
    measure(s_admin, "Admin Faculty List", "/api/v1/faculty?page=1&per_page=20")
    measure(s_admin, "Admin Courses List + Counts", "/api/v1/courses?page=1&per_page=20")
    if stu_data.get("items"):
        sid = stu_data["items"][0]["id"]
        measure(s_admin, "Admin Student Report Card", f"/api/v1/reports/student/{sid}")

    s_teacher = login("teacher1", "Teacher@123")
    t_courses = measure(s_teacher, "Teacher My Courses", "/api/v1/courses")
    measure(s_teacher, "Teacher My Students Search", "/api/v1/students?q=22JECRC")
    if t_courses.get("items"):
        cid = t_courses["items"][0]["id"]
        measure(s_teacher, "Teacher Attendance Sheet", f"/api/v1/attendance/sheet?course_id={cid}")
        measure(s_teacher, "Teacher Course Summary", f"/api/v1/reports/course/{cid}")

    s_student = login("stu001", "Student@123")
    me = measure(s_student, "Student Auth Profile", "/api/v1/auth/me")
    measure(s_student, "Student My Courses", "/api/v1/courses")
    if me.get("user", {}).get("student_id"):
        sid = me["user"]["student_id"]
        measure(s_student, "Student Report Card", f"/api/v1/reports/student/{sid}")

    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="JECRC SMS Performance Check")
    parser.add_argument("--base-url", help="Optional live server base URL (e.g. http://127.0.0.1:5000)")
    args = parser.parse_args()

    if args.base_url:
        results = run_against_live_server(args.base_url)
    else:
        results = run_against_flask_test_client()

    print("\nJECRC SMS Performance Verification (Target <= 3.000s)")
    print("-" * 74)
    print(f"{'Endpoint / Check':<42} {'HTTP':<6} {'Time (s)':<10} {'Result'}")
    print("-" * 74)
    all_passed = True
    for name, status, elapsed, ok in results:
        tag = "PASS" if ok else "FAIL"
        if not ok:
            all_passed = False
        print(f"{name:<42} {status:<6} {elapsed:<10.4f} {tag}")
    print("-" * 74)
    print(f"Overall Status: {'ALL TARGETS MET' if all_passed else 'FAILED'}\n")
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
