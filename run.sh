#!/usr/bin/env bash
set -euo pipefail

if [ ! -x ".venv/bin/python" ]; then
    echo "[Setup] Creating virtual environment..."
    python3 -m venv .venv
fi

echo "[Setup] Installing dependencies..."
.venv/bin/python -m pip install --quiet -r requirements.txt

if [ ! -f ".env" ] && [ -f ".env.example" ]; then
    echo "[Setup] Creating .env from .env.example..."
    cp .env.example .env
fi

echo "[Setup] Initializing database schema..."
.venv/bin/python run.py --init-db

echo "[Setup] Seeding demo data if needed..."
.venv/bin/python seed.py

echo "[Start] Launching JECRC Student Management System..."
exec .venv/bin/python run.py
