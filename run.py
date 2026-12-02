"""Application runner supporting --init-db, development server, and production Waitress."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from waitress import serve

from app import create_app
from app.extensions import db


def main() -> None:
    default_env = os.getenv("APP_ENV", "development").strip().lower()
    default_host = os.getenv("HOST", "0.0.0.0" if default_env == "production" else "127.0.0.1")

    parser = argparse.ArgumentParser(description="JECRC Student Management System runner")
    parser.add_argument(
        "--init-db",
        action="store_true",
        help="Create database tables directly and exit.",
    )
    parser.add_argument(
        "--host",
        default=default_host,
        help="Host interface to bind (default: 127.0.0.1 dev, 0.0.0.0 prod)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("PORT", "5000")),
        help="TCP port to listen on (default: 5000)",
    )
    parser.add_argument(
        "--prod",
        action="store_true",
        help="Force production Waitress server mode.",
    )
    args = parser.parse_args()

    env_mode = "production" if args.prod else os.getenv("APP_ENV", "development").strip().lower()
    app = create_app(config_name=env_mode)

    if args.init_db:
        Path(app.instance_path).mkdir(parents=True, exist_ok=True)
        with app.app_context():
            db.create_all()
        print("[DB] Database tables verified/created successfully.")
        return

    if env_mode == "production":
        print(f"[Server] Serving production app via Waitress on http://{args.host}:{args.port}")
        serve(
            app,
            host=args.host,
            port=args.port,
            threads=8,
            trusted_proxy="*",
            trusted_proxy_count=2,
            trusted_proxy_headers={
                "x-forwarded-for",
                "x-forwarded-proto",
                "x-forwarded-host",
                "x-forwarded-port",
            },
        )
    else:
        print(f"[Server] Starting development server on http://{args.host}:{args.port}")
        app.run(host=args.host, port=args.port, debug=False)


if __name__ == "__main__":
    main()
