# Task Manager — Project Instructions & Developer Guide

Complete setup, architecture, usage, API, database migration, and deployment instructions for the Flask Task Manager application.

---

## 1. Prerequisites

- **Python:** 3.11+ (tested locally with Python 3.14.0; `runtime.txt` targets `python-3.11.0`)
- **Git** and **pip** / `venv`

---

## 2. Local Environment Setup

### Step 1: Clone & enter the project
```powershell
git clone https://github.com/kulaladithya99-spec/task-manager-flask
cd "Task Manager App"
```

### Step 2: Create and activate a virtual environment
**Windows (PowerShell):**
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

**macOS / Linux:**
```bash
python3 -m venv venv
source venv/bin/activate
```

### Step 3: Install dependencies
```powershell
pip install -r requirements.txt
```

### Step 4: Configure environment variables (`.env`)
Create a `.env` file in the project root (`.env` is gitignored):

```env
SECRET_KEY=replace-with-a-long-random-secret-key
# Optional: defaults to sqlite:///taskmanager.db (stored in instance/taskmanager.db)
DATABASE_URL=sqlite:///taskmanager.db
# Optional: set to true only during local debugging (defaults to false)
FLASK_DEBUG=false
```

Generate a strong `SECRET_KEY`:
```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

---

## 3. Database Setup & Migrations

### Upgrading an existing database
```powershell
flask --app run db upgrade
```

Inspect current migration state:
```powershell
flask --app run db current
flask --app run db heads
flask --app run db history
```

### Initializing a brand-new empty database
The earliest existing Alembic migration (`1ccea6753c94`) alters existing tables without an initial `create_table` revision. When starting from a completely empty database (no `instance/taskmanager.db` yet), create the tables first and stamp the Alembic head:

```powershell
python -c "from app import create_app; from app.models import db; app = create_app(); app.app_context().push(); db.create_all()"
flask --app run db stamp head
```

---

## 4. Running the Application

### Development server
```powershell
python run.py
```
Or via Flask CLI:
```powershell
flask --app run run
```
Open `http://127.0.0.1:5000` in your browser.

### Production server (Gunicorn / Render)
`Procfile` defines the production entrypoint:
```text
web: gunicorn run:app
```
Ensure `SECRET_KEY` and `DATABASE_URL` are set in your hosting environment and `flask --app run db upgrade` runs before startup.

---

## 5. Project Structure

```text
Task Manager App/
├── app/
│   ├── __init__.py          # App factory, extensions, CSRF, login loader, 404 handler
│   ├── models.py            # SQLAlchemy models: User, Category, Task
│   ├── form.py              # Flask-WTF TaskForm
│   ├── decorators.py        # @token_required JWT bearer verification decorator
│   ├── api_auth.py          # Stateless JSON JWT API (/api/login, /api/tasks)
│   ├── auth/routes.py       # Register, login, POST logout, profile, settings
│   ├── dashboard/routes.py  # Landing page (logged out) & analytics dashboard
│   ├── tasks/routes.py      # Task CRUD, filters, pagination, hide/restore, categories
│   ├── static/style.css     # Shared SaaS design tokens, layout, responsive styles
│   ├── templates/           # Jinja2 templates (welcome, auth, dashboard, tasks, 404)
│   └── tests/               # pytest suite (conftest, test_routes, test_jwt_auth, test_app_bugs)
├── docs/                    # Project documentation and internal reports
├── migrations/              # Flask-Migrate / Alembic revisions
├── Procfile                 # Gunicorn start command
├── requirements.txt         # Pinned Python dependencies
├── run.py                   # Local app runner
└── runtime.txt              # Target Python version
```

---

## 6. Web Routes & Security Model

- **Authentication & Account (`/auth`):**
  - `GET/POST /auth/register`, `GET/POST /auth/login` (case-insensitive email lookup, open-redirect protection via `_is_safe_redirect`)
  - `POST /auth/logout` (POST-only with CSRF protection)
  - `GET /auth/profile`, `GET/POST /auth/settings` (username & password updates)
- **Dashboard & Welcome:**
  - `GET /` (renders `welcome.html` when logged out; Dashboard summary when logged in)
  - `GET /welcome`
- **Tasks & Categories (`/tasks`):**
  - `GET /tasks/` (search with escaped `LIKE` wildcards, status/priority/category filters, 5-per-page pagination)
  - `GET/POST /tasks/add`, `GET/POST /tasks/edit/<id>`
  - `POST /tasks/complete/<id>`, `POST /tasks/toggle_hide/<id>`, `POST /tasks/delete/<id>`
  - `GET /tasks/hidden`
  - `POST /tasks/category/add`, `POST /tasks/category/delete/<cat_id>`
- **CSRF Protection:** Enabled globally via `CSRFProtect`. All web `<form method="POST">` submissions require `csrf_token`. Only the stateless `api_auth` blueprint is CSRF-exempt.

---

## 7. JWT JSON API Usage

### Obtain a token (`POST /api/login`)
```bash
curl -X POST http://127.0.0.1:5000/api/login \
  -H "Content-Type: application/json" \
  -d "{\"email\":\"user@example.com\",\"password\":\"yourpassword\"}"
```
Response (`200 OK`):
```json
{ "token": "<jwt-hs256-token-valid-1-hour>" }
```

### Fetch active tasks (`GET /api/tasks`)
```bash
curl http://127.0.0.1:5000/api/tasks \
  -H "Authorization: Bearer <jwt-hs256-token>"
```
Returns the authenticated user's active (non-deleted) tasks ordered newest first.

---

## 8. Running Automated Tests

All tests run against an isolated in-memory SQLite database (`sqlite:///:memory:`):

```powershell
.\venv\Scripts\pytest.exe -v
```

Test modules:
- `app/tests/test_routes.py` — Auth, CSRF enforcement, task CRUD, and ownership isolation
- `app/tests/test_jwt_auth.py` — JWT login payload validation, Bearer parsing, claims, expiry, and user isolation
- `app/tests/test_app_bugs.py` — Filtering, pagination, `LIKE` escaping, POST-only mutating routes, hide/restore flashes, length limits, and redirects
