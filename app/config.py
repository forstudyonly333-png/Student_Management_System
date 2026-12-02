"""Application configuration and database fallback resolution."""

import os
import secrets
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

BASE_DIR = Path(__file__).resolve().parent.parent
INSTANCE_DIR = BASE_DIR / "instance"

# Load .env if present (does not overwrite already-exported environment variables)
load_dotenv(BASE_DIR / ".env")


def mask_database_url(url: str) -> str:
    """Return a log-safe database URL with any password masked."""
    if not url or url.startswith("sqlite"):
        return url
    try:
        parts = urlsplit(url)
        if parts.password is not None:
            user = parts.username or ""
            host = parts.hostname or ""
            port = f":{parts.port}" if parts.port else ""
            netloc = f"{user}:***@{host}{port}"
            return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
    except ValueError:
        pass
    return "<database-url>"


def is_truthy(value: str | None) -> bool:
    """Parse common boolean environment variable representations."""
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


def resolve_database_uri(
    database_url: str | None = None,
    use_sqlite_fallback: bool | None = None,
    instance_path: Path | None = None,
) -> tuple[str, str]:
    """Resolve the active database URI, falling back to SQLite if configured.

    Returns a tuple of ``(uri, startup_message)``. Exits the process with a
    readable explanation when PostgreSQL is unreachable and fallback is disabled.
    """
    target_url = (
        database_url
        or os.getenv("DATABASE_URL")
        or "postgresql+psycopg://postgres:password@localhost:5432/jecrc_sms"
    )
    if target_url.startswith("postgres://"):
        target_url = "postgresql+psycopg://" + target_url[len("postgres://") :]
    elif target_url.startswith("postgresql://"):
        target_url = "postgresql+psycopg://" + target_url[len("postgresql://") :]
    fallback_enabled = (
        use_sqlite_fallback
        if use_sqlite_fallback is not None
        else is_truthy(os.getenv("USE_SQLITE_FALLBACK", "true"))
    )
    resolved_instance = Path(instance_path or INSTANCE_DIR)
    resolved_instance.mkdir(parents=True, exist_ok=True)
    sqlite_file = resolved_instance / "jecrc_sms.db"
    sqlite_uri = f"sqlite:///{sqlite_file.as_posix()}"

    if target_url.startswith("sqlite"):
        return target_url, f"[DB] Using SQLite database: {target_url}"

    # Probe PostgreSQL connectivity with a short timeout before booting the app
    try:
        connect_args = {"connect_timeout": 3} if "postgresql" in target_url else {}
        probe_engine = create_engine(target_url, connect_args=connect_args, pool_pre_ping=True)
        with probe_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        probe_engine.dispose()
        return target_url, f"[DB] Connected to PostgreSQL: {mask_database_url(target_url)}"
    except (SQLAlchemyError, OSError) as exc:
        if fallback_enabled:
            msg = (
                f"[DB] PostgreSQL unreachable ({mask_database_url(target_url)}). "
                f"Falling back to SQLite: {sqlite_file}"
            )
            return sqlite_uri, msg

        error_text = (
            "\n[ERROR] Cannot connect to PostgreSQL and USE_SQLITE_FALLBACK is disabled.\n"
            f"  Target URL : {mask_database_url(target_url)}\n"
            f"  Reason     : {exc.__class__.__name__}: {exc}\n\n"
            "How to fix:\n"
            "  1. Ensure the PostgreSQL 15+ service is running on the configured host/port.\n"
            "  2. Verify the database exists and credentials in .env (DATABASE_URL) are correct.\n"
            "  3. Or set USE_SQLITE_FALLBACK=true in .env to run with local SQLite.\n"
        )
        print(error_text, file=sys.stderr)
        sys.exit(1)


class Config:
    """Base Flask configuration."""

    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False
    REMEMBER_COOKIE_HTTPONLY = True
    WTF_CSRF_HEADERS = ["X-CSRFToken", "X-CSRF-Token"]
    WTF_CSRF_TIME_LIMIT = 3600
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_HEADERS_ENABLED = True
    MAX_CONTENT_LENGTH = 2 * 1024 * 1024  # 2 MB request limit
    JSON_SORT_KEYS = False


class DevelopmentConfig(Config):
    """Development configuration."""

    DEBUG = False
    TESTING = False
    SECRET_KEY = os.getenv("SECRET_KEY") or secrets.token_hex(32)


class ProductionConfig(Config):
    """Production configuration with strict HTTPS and secret enforcement."""

    DEBUG = False
    TESTING = False
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True

    def __init__(self) -> None:
        secret = os.getenv("SECRET_KEY", "").strip()
        if not secret or secret == "change-me-to-a-random-64-char-hex-secret":
            raise RuntimeError(
                "SECRET_KEY must be set to a strong unique value in production."
            )
        self.SECRET_KEY = secret


class TestingConfig(Config):
    """Test configuration using in-memory SQLite by default."""

    TESTING = True
    DEBUG = False
    SECRET_KEY = "pytest-ephemeral-secret-key-not-for-production"
    SQLALCHEMY_DATABASE_URI = os.getenv("TEST_DATABASE_URL", "sqlite:///:memory:")
    RATELIMIT_ENABLED = True
    RATELIMIT_STORAGE_URI = "memory://"
