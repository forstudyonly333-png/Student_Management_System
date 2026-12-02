"""Blueprint registration package."""

from app.blueprints.attendance import attendance_bp
from app.blueprints.courses import courses_bp
from app.blueprints.faculty import faculty_bp
from app.blueprints.marks import marks_bp
from app.blueprints.pages import pages_bp
from app.blueprints.reports import reports_bp
from app.blueprints.students import students_bp

__all__ = [
    "attendance_bp",
    "courses_bp",
    "faculty_bp",
    "marks_bp",
    "pages_bp",
    "reports_bp",
    "students_bp",
]
