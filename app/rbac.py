"""Server-side authentication and role-based access control (RBAC) helpers."""

from __future__ import annotations

from functools import wraps
from typing import Callable

from flask import g, jsonify, redirect, render_template, request, session, url_for
from sqlalchemy import select

from app.extensions import db
from app.models import Course, Enrollment, User


def _is_api_request() -> bool:
    return request.path.startswith("/api/")


def get_current_user() -> User | None:
    """Load the authenticated active user for this request and cache on flask.g."""
    if hasattr(g, "_current_user_loaded"):
        return g.current_user

    user_id = session.get("user_id")
    user = None
    if isinstance(user_id, int):
        user = db.session.get(User, user_id)
        if user is None or not user.is_active:
            session.clear()
            user = None

    g.current_user = user
    g._current_user_loaded = True
    return user


def login_required(fn: Callable) -> Callable:
    """Ensure the request has a valid authenticated session."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = get_current_user()
        if user is None:
            if _is_api_request():
                return jsonify({"error": "Authentication required."}), 401
            return redirect(url_for("pages.login_page"))
        return fn(*args, **kwargs)

    return wrapper


def roles_required(*allowed_roles: str) -> Callable:
    """Ensure the authenticated user holds one of the allowed roles."""

    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        @login_required
        def wrapper(*args, **kwargs):
            user = g.current_user
            if user.role not in allowed_roles:
                if _is_api_request():
                    return jsonify({"error": "You do not have permission to perform this action."}), 403
                return (
                    render_template(
                        "error.html",
                        status_code=403,
                        title="Access Denied",
                        message="You do not have permission to view this page.",
                    ),
                    403,
                )
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def teacher_owns_course(user: User, course_id: int) -> bool:
    """Return True if the teacher is assigned to the specified course."""
    if user.role != "teacher" or user.faculty_id is None:
        return False
    stmt = select(Course.id).where(Course.id == course_id, Course.faculty_id == user.faculty_id)
    return db.session.execute(stmt).scalar_one_or_none() is not None


def teacher_teaches_student(user: User, student_id: int) -> bool:
    """Return True if the student is enrolled in at least one course taught by the teacher."""
    if user.role != "teacher" or user.faculty_id is None:
        return False
    stmt = (
        select(Enrollment.id)
        .join(Course, Enrollment.course_id == Course.id)
        .where(Course.faculty_id == user.faculty_id, Enrollment.student_id == student_id)
        .limit(1)
    )
    return db.session.execute(stmt).scalar_one_or_none() is not None
