# JECRC Student Management System (JECRC SMS)

A production-quality, role-based Student Management System built for **JECRC University** using **Flask**, **SQLAlchemy 2.x**, **PostgreSQL 15+** (with automatic **SQLite fallback**), and **vanilla HTML5 / CSS3 / JavaScript** (offline-capable, zero CDN dependencies).

---

## Key Features
- **Role-Based Access Control (Server-Enforced)**:
  - **Administrator**: Full CRUD for Students, Faculty, Courses, and Enrollments; institutional overview dashboard with SVG department bar chart; student report cards; safe delete checks for referenced records.
  - **Teacher / Faculty**: Scoped view of assigned courses and enrolled students; bulk attendance marking & editing (blocks future dates); bulk assessment marks entry & editing; SQL-aggregated course performance summary.
  - **Student**: Read-only profile, enrolled courses, course-wise attendance with `< 75%` warning badges, marks & grades, and a **printable Academic Report Card** with CGPA.
- **Security**: Werkzeug `scrypt` password hashing, `HttpOnly` + `SameSite=Lax` session cookies (`Secure` in production), rate-limited login (`5/min/IP`), CSRF protection (`X-CSRFToken`), strict ORM/parameterized queries, XSS-safe DOM rendering (`textContent`), input sanitization, and security headers (`CSP`, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, plus `HSTS` & HTTPS enforcement in production).
- **3NF Database & Automatic Fallback**: Full relational schema with `CHECK`, `UNIQUE`, `FOREIGN KEY` (`ON DELETE RESTRICT` / `CASCADE`), and composite indexes. Automatically falls back to `instance/jecrc_sms.db` when `USE_SQLITE_FALLBACK=true` and PostgreSQL is unreachable.

---

## 1. Prerequisites
- **Python 3.11+** (tested on Python 3.11–3.14 for Windows)
- **PostgreSQL 15+** (optional if using SQLite fallback for offline demo)
- **pgAdmin 4** (to inspect PostgreSQL tables and data visually)

---

## 2. Create the PostgreSQL Database & Least-Privilege App User
Connect to PostgreSQL as the `postgres` superuser (via `psql` or pgAdmin Query Tool) and run these exact SQL commands:

```sql
-- 1. Create a dedicated least-privilege application user (NOT superuser)
CREATE USER jecrc_app WITH PASSWORD 'jecrc_app_pass';

-- 2. Create the application database owned by jecrc_app (or grant schema rights)
CREATE DATABASE jecrc_sms;

-- 3. Connect to jecrc_sms and grant least-privilege permissions
\c jecrc_sms
GRANT CONNECT ON DATABASE jecrc_sms TO jecrc_app;
GRANT USAGE, CREATE ON SCHEMA public TO jecrc_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO jecrc_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO jecrc_app;
```

*(Optional)* For running `pytest` against PostgreSQL too:
```sql
CREATE DATABASE jecrc_sms_test OWNER jecrc_app;
```

---

## 3. Configure Environment (`.env`)
Copy `.env.example` to `.env` and update values:

```powershell
copy .env.example .env
```

Example `.env`:
```ini
APP_ENV=development
SECRET_KEY=replace-with-output-of-python-secrets-token-hex-32
DATABASE_URL=postgresql+psycopg://jecrc_app:jecrc_app_pass@localhost:5432/jecrc_sms
USE_SQLITE_FALLBACK=true
HOST=127.0.0.1
PORT=5000
RATELIMIT_STORAGE_URI=memory://
```

Generate a strong `SECRET_KEY`:
```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

---

## 4. Quick One-Command Start (Windows / Linux)
- **Windows**:
  ```bat
  run.bat
  ```
- **Linux / macOS**:
  ```bash
  chmod +x run.sh && ./run.sh
  ```

`run.bat` / `run.sh` automatically creates `.venv`, installs `requirements.txt`, copies `.env.example` if `.env` is missing, creates tables, seeds the demo data, and starts the server on `http://127.0.0.1:5000`.

---

## 5. Manual Setup Steps

### Install Dependencies
```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

### Initialize Tables (Migrations or Direct Init)
Option A — Using Flask-Migrate (Alembic):
```powershell
set FLASK_APP=app:create_app
flask db upgrade
```

Option B — Direct table creation:
```powershell
python run.py --init-db
```

### Seed Demo Data (Idempotent)
Safe to run multiple times; populates 5 departments (`CSE`, `CSE-AI`, `ECE`, `ME`, `CE`), 1 admin, 5 teachers, 20 courses, 500 students, ~1,500 enrollments, 12,000+ attendance records, and 3,000+ marks records:
```powershell
python seed.py
```

### Start the Server
Development:
```powershell
python run.py
```
Production (Waitress WSGI server):
```powershell
set APP_ENV=production
python run.py --prod --host 0.0.0.0 --port 8000
```

Open **http://127.0.0.1:5000** in your browser.

---

## 6. Demo Login Credentials
| Role | Username | Password | Notes |
|---|---|---|---|
| **Administrator** | `admin` | `Admin@123` | Full system access |
| **Teacher / Faculty** | `teacher1` | `Teacher@123` | Also `teacher2` .. `teacher5` |
| **Student** | `stu001` | `Student@123` | Also `stu002` .. `stu500` (`stu001` has a `<75%` alert course for demo) |

---

## 7. Switching to SQLite Fallback
- Keep `USE_SQLITE_FALLBACK=true` in `.env`. If PostgreSQL is stopped or unreachable, the app prints:
  `[DB] PostgreSQL unreachable (...). Falling back to SQLite: instance/jecrc_sms.db`
- To force SQLite explicitly, set `DATABASE_URL=sqlite:///instance/jecrc_sms.db` in `.env`.
- To require PostgreSQL strictly (fail fast if down), set `USE_SQLITE_FALLBACK=false`.

---

## 8. Viewing Data in pgAdmin 4
1. Open **pgAdmin 4** and connect to your local PostgreSQL server.
2. Expand **Servers -> PostgreSQL 15+ -> Databases -> jecrc_sms -> Schemas -> public -> Tables**.
3. Right-click any table (e.g., `students`, `courses`, `attendance`, `marks`) and select **View/Edit Data -> First 100 Rows**.

---

## 9. Running Automated Tests & Performance Checks
Run the full `pytest` suite (runs against SQLite in-memory by default, or PostgreSQL when `TEST_DATABASE_URL` is set):
```powershell
pytest -v
```

Run the performance benchmark against the seeded 500-student / 12,000-attendance dataset (all endpoints must complete in `<= 3.0s`):
```powershell
python tests/perf_check.py
```
Or benchmark a running server over HTTP:
```powershell
python tests/perf_check.py --base-url http://127.0.0.1:5000
```

---

## 10. Grading Scale (10-Point JECRC Scale)
| Percentage | Letter Grade | Grade Points |
|---|---|---|
| >= 90% | O | 10 |
| >= 80% | A+ | 9 |
| >= 70% | A | 8 |
| >= 60% | B+ | 7 |
| >= 50% | B | 6 |
| >= 45% | C | 5 |
| >= 40% | P | 4 |
| < 40% | F | 0 |

---

## 11. Entity-Relationship (ER) Diagram
Rendered image: [`docs/er_diagram.png`](docs/er_diagram.png)

```mermaid
erDiagram
    DEPARTMENTS ||--o{ STUDENTS : "has"
    DEPARTMENTS ||--o{ FACULTY : "employs"
    STUDENTS ||--o| USERS : "authenticates"
    FACULTY ||--o| USERS : "authenticates"
    FACULTY ||--o{ COURSES : "teaches"
    STUDENTS ||--o{ ENROLLMENTS : "enrolls"
    COURSES ||--o{ ENROLLMENTS : "contains"
    ENROLLMENTS ||--o{ ATTENDANCE : "tracks"
    ENROLLMENTS ||--o{ MARKS : "records"

    DEPARTMENTS {
        int id PK
        string name UK
    }
    STUDENTS {
        int id PK
        string roll_no UK
        string name
        string email UK
        int department_id FK
        int semester
        string phone
    }
    FACULTY {
        int id PK
        string employee_id UK
        string name
        string email UK
        int department_id FK
    }
    USERS {
        int id PK
        string username UK
        string password_hash
        string role
        int student_id FK
        int faculty_id FK
        bool is_active
    }
    COURSES {
        int id PK
        string code UK
        string name
        int credits
        int semester
        int faculty_id FK
    }
    ENROLLMENTS {
        int id PK
        int student_id FK
        int course_id FK
    }
    ATTENDANCE {
        int id PK
        int enrollment_id FK
        date date
        string status
    }
    MARKS {
        int id PK
        int enrollment_id FK
        string assessment
        float max_marks
        float obtained
    }
```

---

## 12. HTTPS Production Deployment Note
When `APP_ENV=production`:
- `Flask-Talisman` enforces HTTPS redirects, sets `Strict-Transport-Security` (HSTS), and enables `SESSION_COOKIE_SECURE=True`.
- Run Waitress (`python run.py --prod --host 127.0.0.1 --port 8000`) behind a TLS-terminating reverse proxy such as **Nginx**, **Caddy**, or **IIS**, forwarding `X-Forwarded-Proto: https` and `X-Forwarded-For`, or deploy on a managed PaaS (Render, Railway, Azure App Service) that terminates TLS at the edge.
- Never run production with the example `SECRET_KEY`; `ProductionConfig` refuses to start unless a unique `SECRET_KEY` is configured.

---

## 13. Troubleshooting
- **Port 5000 already in use**:
  Change `PORT=5050` in `.env` or run `python run.py --port 5050`. On Windows, find the process with `netstat -ano | findstr :5000`.
- **PostgreSQL is not running**:
  Start the `postgresql-x64-15` (or 16/17) service from Windows Services (`services.msc`), or leave `USE_SQLITE_FALLBACK=true` in `.env` to run immediately on SQLite.
- **Wrong database password / authentication failed**:
  Double-check `DATABASE_URL` in `.env` matches the password set in `CREATE USER jecrc_app WITH PASSWORD '...'`. Special characters in passwords (`@`, `#`, `:`) must be URL-encoded (e.g., `@` -> `%40`).
- **`psycopg` installation errors on Windows**:
  Ensure you are installing `psycopg[binary]` (included in `requirements.txt`), which ships prebuilt wheels and avoids requiring Visual C++ Build Tools or `libpq` headers. Upgrade pip first: `python -m pip install --upgrade pip`.
