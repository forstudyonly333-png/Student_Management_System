"""Authentication blueprint for login, logout, session status, and CSRF tokens."""

from __future__ import annotations

from flask import Blueprint, g, jsonify, request, session
from flask_wtf.csrf import generate_csrf
from sqlalchemy import select

from app.extensions import db, limiter
from app.models import User
from app.rbac import get_current_user, login_required
from app.validators import ValidationError, clean_string, require_json_object

auth_bp = Blueprint("auth", __name__, url_prefix="/api/v1/auth")

ROLE_HOME = {
    "admin": "/admin",
    "teacher": "/teacher",
    "student": "/student",
}


@auth_bp.get("/csrf")
def get_csrf_token():
    """Return a valid CSRF token bound to the current session."""
    return jsonify({"csrf_token": generate_csrf()})


@auth_bp.post("/login")
@limiter.limit("5 per minute")
def login():
    """Authenticate a user and start a secure role-bound session."""
    try:
        data = require_json_object(request.get_json(silent=True), {"username", "password"})
        username = clean_string(data.get("username"), "username", min_len=1, max_len=80, lower=True)
        password = data.get("password")
        if not isinstance(password, str) or not password:
            raise ValidationError("Invalid username or password.", status_code=401)
    except ValidationError as exc:
        if exc.status_code == 400:
            return exc.to_response()
        return jsonify({"error": "Invalid username or password."}), 401

    user = db.session.execute(select(User).where(User.username == username)).scalar_one_or_none()
    if user is None or not user.is_active or not user.check_password(password):
        # Generic error prevents username enumeration
        return jsonify({"error": "Invalid username or password."}), 401

    # Clear old session state to prevent session fixation
    session.clear()
    session["user_id"] = user.id
    session["role"] = user.role
    session.permanent = False
    g.pop("csrf_token", None)
    g.pop("_current_user_loaded", None)

    return jsonify(
        {
            "message": "Login successful.",
            "user": user.to_dict(),
            "redirect_url": ROLE_HOME.get(user.role, "/"),
            "csrf_token": generate_csrf(),
        }
    )


@auth_bp.post("/logout")
@login_required
def logout():
    """Terminate the current session."""
    session.clear()
    g.pop("csrf_token", None)
    g.pop("_current_user_loaded", None)
    return jsonify({"message": "Logged out successfully.", "redirect_url": "/login"})


@auth_bp.get("/me")
@login_required
def current_user_info():
    """Return the authenticated user's profile summary."""
    user = get_current_user()
    payload = user.to_dict()
    if user.student is not None:
        payload["display_name"] = user.student.name
        payload["identifier"] = user.student.roll_no
    elif user.faculty is not None:
        payload["display_name"] = user.faculty.name
        payload["identifier"] = user.faculty.employee_id
    else:
        payload["display_name"] = "System Administrator"
        payload["identifier"] = user.username
    return jsonify({"user": payload})
