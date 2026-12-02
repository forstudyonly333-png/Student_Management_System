"""Server-side validation, input sanitization, and IntegrityError translation."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from flask import jsonify
from sqlalchemy.exc import IntegrityError

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
ROLL_NO_RE = re.compile(r"^(?=.*[A-Z])(?=.*\d)[A-Z0-9-]{5,25}$")
EMP_ID_RE = re.compile(r"^(?=.*[A-Z])(?=.*\d)[A-Z0-9-]{4,25}$")
COURSE_CODE_RE = re.compile(r"^[A-Z]{2,6}[0-9]{2,4}[A-Z]?$")
PHONE_RE = re.compile(r"^\+?[0-9]{10,15}$")
SAFE_TEXT_RE = re.compile(r"^[^\x00-\x1f\x7f<>]+$")
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,50}$")


class ValidationError(Exception):
    """Structured validation exception carrying field-level errors."""

    def __init__(self, message: str, fields: dict[str, str] | None = None, status_code: int = 422):
        super().__init__(message)
        self.message = message
        self.fields = fields or {}
        self.status_code = status_code

    def to_response(self):
        return jsonify({"error": self.message, "fields": self.fields}), self.status_code


def require_json_object(payload: Any, allowed_fields: set[str]) -> dict[str, Any]:
    """Validate that the request body is a JSON object with no unexpected keys."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a valid JSON object.", status_code=400)
    unexpected = sorted(set(payload.keys()) - allowed_fields)
    if unexpected:
        raise ValidationError(
            f"Unexpected field(s): {', '.join(unexpected)}",
            fields={key: "Unexpected field." for key in unexpected},
            status_code=400,
        )
    return payload


def clean_string(
    value: Any,
    field: str,
    *,
    min_len: int = 1,
    max_len: int = 120,
    upper: bool = False,
    lower: bool = False,
    pattern: re.Pattern[str] | None = None,
    pattern_msg: str | None = None,
) -> str:
    """Validate and sanitize a string field."""
    if not isinstance(value, str):
        raise ValidationError("Validation failed.", {field: "Must be a text string."})
    cleaned = " ".join(value.strip().split())
    if upper:
        cleaned = cleaned.upper()
    if lower:
        cleaned = cleaned.lower()

    if len(cleaned) < min_len:
        raise ValidationError("Validation failed.", {field: f"Must be at least {min_len} character(s)."})
    if len(cleaned) > max_len:
        raise ValidationError("Validation failed.", {field: f"Must be at most {max_len} characters."})
    if not SAFE_TEXT_RE.match(cleaned):
        raise ValidationError("Validation failed.", {field: "Contains disallowed characters (<, >, or control chars)."})
    if pattern is not None and not pattern.match(cleaned):
        raise ValidationError("Validation failed.", {field: pattern_msg or "Invalid format."})
    return cleaned


def clean_int(value: Any, field: str, *, min_val: int, max_val: int) -> int:
    """Validate an integer within [min_val, max_val], rejecting booleans and floats."""
    if isinstance(value, bool):
        raise ValidationError("Validation failed.", {field: "Must be a whole number."})
    try:
        if isinstance(value, str):
            value = value.strip()
            if not value.lstrip("-").isdigit():
                raise ValueError
        parsed = int(value)
        if isinstance(value, float) and parsed != value:
            raise ValueError
    except (TypeError, ValueError):
        raise ValidationError("Validation failed.", {field: "Must be a valid integer."})

    if parsed < min_val or parsed > max_val:
        raise ValidationError("Validation failed.", {field: f"Must be between {min_val} and {max_val}."})
    return parsed


def clean_float(value: Any, field: str, *, min_val: float, max_val: float, gt_min: bool = False) -> float:
    """Validate a finite numeric value within bounds."""
    if isinstance(value, bool):
        raise ValidationError("Validation failed.", {field: "Must be a number."})
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        raise ValidationError("Validation failed.", {field: "Must be a valid number."})

    if parsed != parsed:  # NaN check
        raise ValidationError("Validation failed.", {field: "Must be a valid number."})

    if gt_min:
        if parsed <= min_val or parsed > max_val:
            raise ValidationError("Validation failed.", {field: f"Must be > {min_val} and <= {max_val}."})
    else:
        if parsed < min_val or parsed > max_val:
            raise ValidationError("Validation failed.", {field: f"Must be between {min_val} and {max_val}."})
    return round(parsed, 2)


def clean_email(value: Any, field: str = "email") -> str:
    return clean_string(
        value,
        field,
        min_len=5,
        max_len=150,
        lower=True,
        pattern=EMAIL_RE,
        pattern_msg="Enter a valid email address (e.g., name@jecrc.edu.in).",
    )


def clean_phone(value: Any, field: str = "phone") -> str:
    if not isinstance(value, str):
        raise ValidationError("Validation failed.", {field: "Must be a phone number string."})
    compact = re.sub(r"[\s()-]+", "", value.strip())
    if not PHONE_RE.match(compact):
        raise ValidationError(
            "Validation failed.",
            {field: "Enter a valid 10 to 15 digit phone number."},
        )
    return compact


def clean_past_or_today_date(value: Any, field: str = "date") -> date:
    """Validate an ISO YYYY-MM-DD date that is not in the future."""
    if not isinstance(value, str):
        raise ValidationError("Validation failed.", {field: "Date must be in YYYY-MM-DD format."})
    raw = value.strip()
    try:
        parsed = datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        raise ValidationError("Validation failed.", {field: "Date must be in YYYY-MM-DD format."})
    if parsed > date.today():
        raise ValidationError("Validation failed.", {field: "Attendance date cannot be in the future."})
    return parsed


def validate_student_payload(payload: Any, *, partial: bool = False) -> dict[str, Any]:
    allowed = {"roll_no", "name", "email", "department_id", "semester", "phone", "username", "password"}
    data = require_json_object(payload, allowed)
    errors: dict[str, str] = {}
    cleaned: dict[str, Any] = {}

    required = ["roll_no", "name", "email", "department_id", "semester", "phone"]
    if not partial:
        for req in required:
            if req not in data or data[req] is None or data[req] == "":
                errors[req] = "This field is required."
        if errors:
            raise ValidationError("Please fix the highlighted fields.", errors)

    validators = {
        "roll_no": lambda v: clean_string(
            v,
            "roll_no",
            min_len=5,
            max_len=25,
            upper=True,
            pattern=ROLL_NO_RE,
            pattern_msg="Roll number must be 5-25 uppercase alphanumeric characters (e.g., 22JECRC001).",
        ),
        "name": lambda v: clean_string(v, "name", min_len=2, max_len=120),
        "email": lambda v: clean_email(v, "email"),
        "department_id": lambda v: clean_int(v, "department_id", min_val=1, max_val=1000000),
        "semester": lambda v: clean_int(v, "semester", min_val=1, max_val=8),
        "phone": lambda v: clean_phone(v, "phone"),
        "username": lambda v: clean_string(
            v,
            "username",
            min_len=3,
            max_len=50,
            lower=True,
            pattern=USERNAME_RE,
            pattern_msg="Username must be 3-50 letters, digits, '.', '_' or '-'.",
        ),
        "password": lambda v: clean_string(v, "password", min_len=6, max_len=128),
    }

    for key, val in data.items():
        try:
            cleaned[key] = validators[key](val)
        except ValidationError as exc:
            errors.update(exc.fields)

    if errors:
        raise ValidationError("Please fix the highlighted fields.", errors)
    return cleaned


def validate_faculty_payload(payload: Any, *, partial: bool = False) -> dict[str, Any]:
    allowed = {"employee_id", "name", "email", "department_id", "username", "password"}
    data = require_json_object(payload, allowed)
    errors: dict[str, str] = {}
    cleaned: dict[str, Any] = {}

    required = ["employee_id", "name", "email", "department_id"]
    if not partial:
        for req in required:
            if req not in data or data[req] is None or data[req] == "":
                errors[req] = "This field is required."
        if errors:
            raise ValidationError("Please fix the highlighted fields.", errors)

    validators = {
        "employee_id": lambda v: clean_string(
            v,
            "employee_id",
            min_len=4,
            max_len=25,
            upper=True,
            pattern=EMP_ID_RE,
            pattern_msg="Employee ID must be 4-25 uppercase alphanumeric characters (e.g., FAC101).",
        ),
        "name": lambda v: clean_string(v, "name", min_len=2, max_len=120),
        "email": lambda v: clean_email(v, "email"),
        "department_id": lambda v: clean_int(v, "department_id", min_val=1, max_val=1000000),
        "username": lambda v: clean_string(
            v,
            "username",
            min_len=3,
            max_len=50,
            lower=True,
            pattern=USERNAME_RE,
            pattern_msg="Username must be 3-50 letters, digits, '.', '_' or '-'.",
        ),
        "password": lambda v: clean_string(v, "password", min_len=6, max_len=128),
    }

    for key, val in data.items():
        try:
            cleaned[key] = validators[key](val)
        except ValidationError as exc:
            errors.update(exc.fields)

    if errors:
        raise ValidationError("Please fix the highlighted fields.", errors)
    return cleaned


def validate_course_payload(payload: Any, *, partial: bool = False) -> dict[str, Any]:
    allowed = {"code", "name", "credits", "semester", "faculty_id"}
    data = require_json_object(payload, allowed)
    errors: dict[str, str] = {}
    cleaned: dict[str, Any] = {}

    required = ["code", "name", "credits", "semester", "faculty_id"]
    if not partial:
        for req in required:
            if req not in data or data[req] is None or data[req] == "":
                errors[req] = "This field is required."
        if errors:
            raise ValidationError("Please fix the highlighted fields.", errors)

    validators = {
        "code": lambda v: clean_string(
            v,
            "code",
            min_len=4,
            max_len=20,
            upper=True,
            pattern=COURSE_CODE_RE,
            pattern_msg="Course code must look like CS301 or AI501.",
        ),
        "name": lambda v: clean_string(v, "name", min_len=2, max_len=150),
        "credits": lambda v: clean_int(v, "credits", min_val=1, max_val=10),
        "semester": lambda v: clean_int(v, "semester", min_val=1, max_val=8),
        "faculty_id": lambda v: clean_int(v, "faculty_id", min_val=1, max_val=1000000),
    }

    for key, val in data.items():
        try:
            cleaned[key] = validators[key](val)
        except ValidationError as exc:
            errors.update(exc.fields)

    if errors:
        raise ValidationError("Please fix the highlighted fields.", errors)
    return cleaned


def handle_integrity_error(exc: IntegrityError, default_msg: str = "Database constraint violation."):
    """Convert SQLAlchemy IntegrityError into a friendly 409 or 422 JSON response."""
    detail = str(exc.orig).lower() if exc.orig else str(exc).lower()

    if "uq_enrollments_student_course" in detail or (
        "enrollments" in detail and "unique" in detail
    ):
        return jsonify({"error": "Student is already enrolled in this course."}), 409

    if "uq_attendance_enrollment_date" in detail:
        return jsonify({"error": "Attendance for this student and date already exists."}), 409

    if "uq_marks_enrollment_assessment" in detail:
        return jsonify({"error": "Marks for this student and assessment already exist."}), 409

    if "roll_no" in detail:
        return (
            jsonify(
                {
                    "error": "A student with this roll number already exists.",
                    "fields": {"roll_no": "Roll number is already registered."},
                }
            ),
            409,
        )

    if "employee_id" in detail:
        return (
            jsonify(
                {
                    "error": "A faculty member with this employee ID already exists.",
                    "fields": {"employee_id": "Employee ID is already registered."},
                }
            ),
            409,
        )

    if "email" in detail:
        return (
            jsonify(
                {
                    "error": "This email address is already registered.",
                    "fields": {"email": "Email address must be unique."},
                }
            ),
            409,
        )

    if "code" in detail and "courses" in detail:
        return (
            jsonify(
                {
                    "error": "A course with this code already exists.",
                    "fields": {"code": "Course code must be unique."},
                }
            ),
            409,
        )

    if "username" in detail:
        return (
            jsonify(
                {
                    "error": "This username is already taken.",
                    "fields": {"username": "Username must be unique."},
                }
            ),
            409,
        )

    if "unique" in detail or "duplicate key" in detail:
        return jsonify({"error": "A record with the same unique identifier already exists."}), 409

    if "foreign key" in detail or "violates foreign key" in detail or "restrict" in detail:
        return (
            jsonify(
                {
                    "error": "Operation blocked because this record is referenced by other records."
                }
            ),
            409,
        )

    return jsonify({"error": default_msg}), 422
