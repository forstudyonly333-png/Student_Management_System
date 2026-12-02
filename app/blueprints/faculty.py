"""Faculty REST API blueprint (Admin CRUD + Teacher self read)."""

from __future__ import annotations

from flask import Blueprint, jsonify, request
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models import Course, Department, Faculty, User
from app.rbac import get_current_user, roles_required
from app.validators import ValidationError, clean_int, handle_integrity_error, validate_faculty_payload

faculty_bp = Blueprint("faculty", __name__, url_prefix="/api/v1/faculty")

SORT_COLUMNS = {
    "employee_id": Faculty.employee_id,
    "name": Faculty.name,
    "department": Department.name,
    "id": Faculty.id,
}


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@faculty_bp.get("")
@roles_required("admin")
def list_faculty():
    """List all faculty members with search, filter, sort, and pagination."""
    page = clean_int(request.args.get("page", 1), "page", min_val=1, max_val=100000)
    per_page = clean_int(request.args.get("per_page", 20), "per_page", min_val=1, max_val=100)
    q = (request.args.get("q") or "").strip()
    dept_id_raw = request.args.get("department_id")
    sort_key = request.args.get("sort", "employee_id")
    order_dir = (request.args.get("order") or "asc").lower()

    if sort_key not in SORT_COLUMNS:
        sort_key = "employee_id"
    sort_expr = asc(SORT_COLUMNS[sort_key]) if order_dir != "desc" else desc(SORT_COLUMNS[sort_key])

    stmt = select(Faculty).join(Department, Faculty.department_id == Department.id).options(
        joinedload(Faculty.department)
    )

    if dept_id_raw:
        dept_id = clean_int(dept_id_raw, "department_id", min_val=1, max_val=1000000)
        stmt = stmt.where(Faculty.department_id == dept_id)

    if q:
        escaped = f"%{_escape_like(q)}%"
        stmt = stmt.where(
            or_(
                Faculty.name.ilike(escaped, escape="\\"),
                Faculty.employee_id.ilike(escaped, escape="\\"),
            )
        )

    total = db.session.execute(select(func.count()).select_from(stmt.order_by(None).subquery())).scalar_one()
    items = (
        db.session.execute(stmt.order_by(sort_expr, Faculty.id.asc()).offset((page - 1) * per_page).limit(per_page))
        .scalars()
        .all()
    )
    pages = max(1, (total + per_page - 1) // per_page)
    return jsonify(
        {
            "items": [f.to_dict() for f in items],
            "total": total,
            "page": page,
            "per_page": per_page,
            "pages": pages,
        }
    )


@faculty_bp.get("/<int:faculty_id>")
@roles_required("admin", "teacher")
def get_faculty(faculty_id: int):
    """Fetch a single faculty member (teachers may only read their own record)."""
    user = get_current_user()
    if user.role == "teacher" and user.faculty_id != faculty_id:
        return jsonify({"error": "You may only view your own faculty profile."}), 403

    member = db.session.execute(
        select(Faculty).options(joinedload(Faculty.department)).where(Faculty.id == faculty_id)
    ).scalar_one_or_none()
    if member is None:
        return jsonify({"error": "Faculty member not found."}), 404
    return jsonify({"faculty": member.to_dict()})


@faculty_bp.post("")
@roles_required("admin")
def create_faculty():
    """Create a new faculty member (and optional login account)."""
    try:
        cleaned = validate_faculty_payload(request.get_json(silent=True), partial=False)
    except ValidationError as exc:
        return exc.to_response()

    if db.session.get(Department, cleaned["department_id"]) is None:
        return (
            jsonify(
                {
                    "error": "Selected department does not exist.",
                    "fields": {"department_id": "Invalid department."},
                }
            ),
            422,
        )

    username = cleaned.pop("username", None)
    password = cleaned.pop("password", None)
    if (username and not password) or (password and not username):
        return (
            jsonify(
                {
                    "error": "Provide both username and password when creating a faculty login.",
                    "fields": {
                        "username": "Required with password.",
                        "password": "Required with username.",
                    },
                }
            ),
            422,
        )

    member = Faculty(**cleaned)
    try:
        db.session.add(member)
        db.session.flush()
        if username and password:
            user = User(username=username, role="teacher", faculty_id=member.id, is_active=True)
            user.set_password(password)
            db.session.add(user)
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        return handle_integrity_error(exc, "Unable to create faculty member.")

    member = db.session.execute(
        select(Faculty).options(joinedload(Faculty.department)).where(Faculty.id == member.id)
    ).scalar_one()
    return jsonify({"message": "Faculty member created successfully.", "faculty": member.to_dict()}), 201


@faculty_bp.put("/<int:faculty_id>")
@roles_required("admin")
def update_faculty(faculty_id: int):
    """Update faculty member details."""
    member = db.session.get(Faculty, faculty_id)
    if member is None:
        return jsonify({"error": "Faculty member not found."}), 404

    try:
        cleaned = validate_faculty_payload(request.get_json(silent=True), partial=True)
    except ValidationError as exc:
        return exc.to_response()

    cleaned.pop("username", None)
    cleaned.pop("password", None)

    if "department_id" in cleaned and db.session.get(Department, cleaned["department_id"]) is None:
        return (
            jsonify(
                {
                    "error": "Selected department does not exist.",
                    "fields": {"department_id": "Invalid department."},
                }
            ),
            422,
        )

    for key, val in cleaned.items():
        setattr(member, key, val)

    try:
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        return handle_integrity_error(exc, "Unable to update faculty member.")

    member = db.session.execute(
        select(Faculty).options(joinedload(Faculty.department)).where(Faculty.id == member.id)
    ).scalar_one()
    return jsonify({"message": "Faculty member updated successfully.", "faculty": member.to_dict()})


@faculty_bp.delete("/<int:faculty_id>")
@roles_required("admin")
def delete_faculty(faculty_id: int):
    """Delete a faculty member unless assigned to courses."""
    member = db.session.get(Faculty, faculty_id)
    if member is None:
        return jsonify({"error": "Faculty member not found."}), 404

    course_count = db.session.execute(
        select(func.count(Course.id)).where(Course.faculty_id == faculty_id)
    ).scalar_one()
    if course_count > 0:
        return (
            jsonify(
                {
                    "error": (
                        f"Cannot delete {member.name} because they are assigned to {course_count} "
                        "course(s). Reassign those courses before deleting."
                    )
                }
            ),
            409,
        )

    try:
        db.session.delete(member)
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        return handle_integrity_error(exc, "Cannot delete referenced faculty member.")

    return jsonify({"message": "Faculty member deleted successfully."})
