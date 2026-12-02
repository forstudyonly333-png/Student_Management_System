@echo off
setlocal enabledelayedexpansion

if not exist ".venv\Scripts\python.exe" (
    echo [Setup] Creating virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo [Error] Failed to create virtual environment. Ensure Python 3.11+ is installed.
        exit /b 1
    )
)

echo [Setup] Installing dependencies...
".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt
if errorlevel 1 (
    echo [Error] Failed to install dependencies.
    exit /b 1
)

if not exist ".env" (
    if exist ".env.example" (
        echo [Setup] Creating .env from .env.example...
        copy /Y ".env.example" ".env" >nul
    )
)

echo [Setup] Initializing database schema...
".venv\Scripts\python.exe" run.py --init-db
if errorlevel 1 (
    exit /b 1
)

echo [Setup] Seeding demo data if needed...
".venv\Scripts\python.exe" seed.py
if errorlevel 1 (
    exit /b 1
)

echo [Start] Launching JECRC Student Management System...
".venv\Scripts\python.exe" run.py
