"""Server-rendered HTML page routes with role-based redirects."""

from __future__ import annotations

from flask import Blueprint, g, redirect, render_template, url_for

from app.auth import ROLE_HOME
from app.rbac import get_current_user, roles_required

pages_bp = Blueprint("pages", __name__)


@pages_bp.get("/")
def index():
    """Redirect authenticated users to their role home, or to login."""
    user = get_current_user()
    if user is None:
        return redirect(url_for("pages.login_page"))
    return redirect(ROLE_HOME.get(user.role, "/login"))


@pages_bp.get("/login")
def login_page():
    """Render the login screen (or redirect if already signed in)."""
    user = get_current_user()
    if user is not None:
        return redirect(ROLE_HOME.get(user.role, "/"))
    return render_template("login.html")


@pages_bp.get("/admin")
@roles_required("admin")
def admin_dashboard():
    """Render the Administrator portal."""
    return render_template("admin_dashboard.html", current_user=g.current_user)


@pages_bp.get("/teacher")
@roles_required("teacher")
def teacher_dashboard():
    """Render the Faculty / Teacher portal."""
    return render_template("teacher_dashboard.html", current_user=g.current_user)


@pages_bp.get("/student")
@roles_required("student")
def student_dashboard():
    """Render the Student portal."""
    return render_template("student_dashboard.html", current_user=g.current_user)
