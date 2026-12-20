# Task Manager App

A full-stack task management web application built with **Flask**, **SQLAlchemy**, **Flask-Login**, **Flask-WTF**, **Flask-Migrate**, and **PyJWT**.

## Live Demo
https://task-manager-flask-qpgq.onrender.com

## Features
- **Authentication & Security:** Registration and login with Werkzeug password hashing, CSRF protection on all web forms and state-changing actions, open-redirect validation, and stateless JWT API endpoints (`/api/login`, `/api/tasks`)
- **Dashboard:** Task summary counters (`Total`, `Completed`, `Pending`, `Overdue`), overall completion progress bar, recent tasks, and per-category task counts
- **Task Management:** Add, edit, complete/undo, hide/restore (`/tasks/hidden`), and permanently delete tasks
- **Organization & Search:** Per-user categories, priority badges (`low`, `medium`, `high`), due-date overdue highlighting, multi-filter search bar, and pagination
- **Account Management:** Profile statistics and account settings (display name and password updates)
- **Responsive SaaS UI:** Accessible desktop, tablet, and mobile layouts (`320px` to `1440px+`)

## Tech Stack
- Python / Flask (`3.1.3`)
- Flask-SQLAlchemy & Flask-Migrate (SQLite locally / PostgreSQL in production)
- Flask-Login & Flask-WTF (CSRF & forms)
- PyJWT (`HS256` API auth)
- Jinja2 templates & custom CSS design system
- Pytest (`65` automated tests)

## Quick Start (Run Locally)

1. **Clone the repository**
   ```powershell
   git clone https://github.com/kulaladithya99-spec/task-manager-flask
   cd "Task Manager App"
   ```

2. **Create and activate a virtual environment**
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   ```
   *(On macOS/Linux: `python3 -m venv venv && source venv/bin/activate`)*

3. **Install dependencies**
   ```powershell
   pip install -r requirements.txt
   ```

4. **Create a `.env` file in the project root**
   ```env
   SECRET_KEY=your-long-random-secret-key
   DATABASE_URL=sqlite:///taskmanager.db
   FLASK_DEBUG=false
   ```

5. **Prepare the database**
   - For an existing database:
     ```powershell
     flask --app run db upgrade
     ```
   - For a brand-new empty database:
     ```powershell
     python -c "from app import create_app; from app.models import db; app = create_app(); app.app_context().push(); db.create_all()"
     flask --app run db stamp head
     ```

6. **Run the application**
   ```powershell
   python run.py
   ```
   Open `http://127.0.0.1:5000` in your browser.

## Run Tests
```powershell
.\venv\Scripts\pytest.exe -v
```

## Documentation
- Full setup, architecture, route map, JWT API usage, and deployment instructions: [docs/PROJECT_INSTRUCTIONS.md](docs/PROJECT_INSTRUCTIONS.md)
