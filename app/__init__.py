"""Flask application factory for JECRC Student Management System."""

from __future__ import annotations

import logging
import os
from typing import Any

from flask import Flask, jsonify, render_template, request
from flask_limiter.errors import RateLimitExceeded
from flask_talisman import Talisman
from flask_wtf.csrf import CSRFError
from sqlalchemy import event
from sqlalchemy.engine import Engine
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from app.auth import auth_bp
from app.blueprints import (
    attendance_bp,
    courses_bp,
    faculty_bp,
    marks_bp,
    pages_bp,
    reports_bp,
    students_bp,
)
from app.config import DevelopmentConfig, ProductionConfig, TestingConfig, resolve_database_uri
from app.extensions import csrf, db, limiter, migrate
from app.rbac import get_current_user
from app.validators import ValidationError

logger = logging.getLogger(__name__)


@event.listens_for(Engine, "connect")
def _set_sqlite_pragma(dbapi_connection, _connection_record):
    """Ensure SQLite enforces foreign keys and ON DELETE rules identically to PostgreSQL."""
    if dbapi_connection.__class__.__module__.startswith("sqlite3"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def create_app(
    config_name: str | None = None,
    config_overrides: dict[str, Any] | None = None,
) -> Flask:
    """Create and configure the Flask application."""
    app = Flask(
        __name__,
        template_folder="../templates",
        static_folder="../static",
        instance_relative_config=True,
    )

    env_mode = (config_name or os.getenv("APP_ENV") or "development").strip().lower()
    if env_mode == "testing":
        app.config.from_object(TestingConfig)
    elif env_mode == "production":
        app.config.from_object(ProductionConfig())
    else:
        app.config.from_object(DevelopmentConfig)

    if config_overrides:
        app.config.update(config_overrides)

    if not app.config.get("TESTING") and not app.config.get("SQLALCHEMY_DATABASE_URI"):
        db_uri, startup_msg = resolve_database_uri(instance_path=app.instance_path)
        app.config["SQLALCHEMY_DATABASE_URI"] = db_uri
        app.config["ACTIVE_DB_MESSAGE"] = startup_msg
        if os.getenv("JECRC_QUIET_DB_LOG") != "1":
            print(startup_msg, flush=True)

    # Bind extensions
    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)
    limiter.init_app(app)

    # Import models so Alembic / SQLAlchemy metadata sees all tables
    from app import models  # noqa: F401

    # Production HTTPS / HSTS enforcement via Flask-Talisman
    csp = {
        "default-src": "'self'",
        "script-src": "'self'",
        "style-src": "'self' https://fonts.googleapis.com",
        "img-src": "'self' data:",
        "font-src": "'self' https://fonts.gstatic.com",
        "object-src": "'none'",
        "frame-ancestors": "'none'",
        "base-uri": "'self'",
        "form-action": "'self'",
    }
    if env_mode == "production":
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1)
        Talisman(
            app,
            force_https=True,
            strict_transport_security=True,
            strict_transport_security_max_age=31536000,
            content_security_policy=csp,
            frame_options="DENY",
            referrer_policy="strict-origin-when-cross-origin",
        )
    else:
        @app.after_request
        def add_security_headers(response):
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; "
                "style-src 'self' https://fonts.googleapis.com; "
                "img-src 'self' data:; font-src 'self' https://fonts.gstatic.com; "
                "object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
            )
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("X-Frame-Options", "DENY")
            response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
            return response

    @app.context_processor
    def inject_user():
        return {"current_user": get_current_user()}

    # Register blueprints
    app.register_blueprint(auth_bp)
    app.register_blueprint(students_bp)
    app.register_blueprint(faculty_bp)
    app.register_blueprint(courses_bp)
    app.register_blueprint(attendance_bp)
    app.register_blueprint(marks_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(pages_bp)

    _register_error_handlers(app)
    return app


def _register_error_handlers(app: Flask) -> None:
    @app.errorhandler(ValidationError)
    def handle_validation_error(exc: ValidationError):
        return exc.to_response()

    @app.errorhandler(CSRFError)
    def handle_csrf_error(exc: CSRFError):
        if request.path.startswith("/api/"):
            return jsonify({"error": "CSRF token missing or invalid."}), 400
        return (
            render_template(
                "error.html",
                status_code=400,
                title="Security Check Failed",
                message="Your session token expired. Please refresh and try again.",
            ),
            400,
        )

    @app.errorhandler(RateLimitExceeded)
    def handle_rate_limit(exc: RateLimitExceeded):
        if request.path.startswith("/api/"):
            return (
                jsonify(
                    {
                        "error": "Too many login attempts. Please wait a minute and try again."
                    }
                ),
                429,
            )
        return (
            render_template(
                "error.html",
                status_code=429,
                title="Too Many Requests",
                message="Please wait a minute before trying again.",
            ),
            429,
        )

    @app.errorhandler(HTTPException)
    def handle_http_exception(exc: HTTPException):
        code = exc.code or 500
        if request.path.startswith("/api/"):
            return jsonify({"error": exc.description or "Request failed."}), code
        return (
            render_template(
                "error.html",
                status_code=code,
                title=exc.name or "Error",
                message=exc.description or "An unexpected error occurred.",
            ),
            code,
        )

    @app.errorhandler(Exception)
    def handle_unexpected_error(exc: Exception):
        logger.exception("Unhandled application exception on %s", request.path, exc_info=exc)
        if request.path.startswith("/api/"):
            return jsonify({"error": "An internal server error occurred."}), 500
        return (
            render_template(
                "error.html",
                status_code=500,
                title="Server Error",
                message="Something went wrong on the server. Please try again.",
            ),
            500,
        )
