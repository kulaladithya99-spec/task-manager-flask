# JWT Authentication Audit & Bug-Fix Report

**Branch:** `fix/jwt-auth-hardening`  
**Base Commit:** `2d6701d` (`merge: integrate JWT authentication`)  
**Date:** 2026-12-03

---

## A. Executive Summary

### What Was Wrong
After integrating `feature/jwt-fix` onto `integration/branch-consolidation` and branching `fix/jwt-auth-hardening`, a security and code-quality audit revealed multiple high-impact bugs across the JWT endpoints, authorization decorator, database schema, CSRF setup, and session logout route:

1. **`POST /api/login` (`app/api_auth.py`)** crashed with unhandled exceptions on missing/invalid JSON or non-object payloads (`request.get_json()` returning `None` or a list), accepted non-string types without validation, did not strip email whitespace, and used deprecated `datetime.utcnow()`.
2. **`@token_required` (`app/decorators.py`)** used `token.replace('Bearer ', '')`, which accepted missing schemes, malformed headers, extra tokens, and non-integer `user_id` claims (including booleans), did not require `exp` / `user_id` claims, and did not verify whether the user still existed in the database.
3. **`GET /api/tasks` (`app/api_auth.py`)** filtered `is_deleted=False`, which silently hid 5 existing legacy tasks in `instance/taskmanager.db` whose `is_deleted` column is `NULL` from before migration `f9b7515d073c`.
4. **`User.password` (`app/models.py` & DB schema)** was originally `VARCHAR(120)`, whereas Werkzeug's `scrypt` hashes in `instance/taskmanager.db` are **162 characters long**. Without a Flask-Migrate migration, PostgreSQL deployments (such as Render) would fail with string truncation errors.
5. **Global CSRF & Logout (`app/__init__.py`, `app/auth/routes.py`, templates)** lacked global `CSRFProtect`, used `GET /auth/logout` (vulnerable to CSRF logout), and lacked `test_config` support in `create_app()`.

### What Was Fixed
All JWT validation, Bearer header parsing, claim verification, deleted-user rejection, `NULL`-safe task filtering, `SECRET_KEY` configuration guards, global `CSRFProtect` (with safe exemption of the stateless `api_auth` blueprint and CSRF tokens added to all web forms), `POST /auth/logout`, `create_app(test_config=None)`, the Alembic migration for `User.password` (`120` → `255`), and a 52-test `pytest` suite were implemented on `fix/jwt-auth-hardening`.

### Current Security & Reliability Status
All **52 automated tests pass** against an isolated in-memory SQLite database. `fix/jwt-auth-hardening` is ready for your review before merging into `integration/branch-consolidation`.

---

## B. Detailed Bug Report

| Bug ID | File | Function / Area | Original Problem | Root Cause | Real Impact | Fix Applied | Why This Fix | Verification |
|---|---|---|---|---|---|---|---|---|
| **JWT-01** | `app/api_auth.py` | `api_login()` | Calling `request.get_json()` without `silent=True` or type checks; calling `data.get(...)` directly | Assumed every client sends a valid JSON object with string `email` and `password` | Missing/malformed JSON or arrays (`[]`) caused unhandled `415`/`AttributeError` 500s; ints/bools could be coerced or fail in Werkzeug | Used `request.get_json(silent=True)`, verified `isinstance(data, dict)`, enforced `isinstance(email, str)` and `isinstance(password, str)`, stripped `email`, rejected empty values with `400` | Explicit strict validation avoids type coercion bugs and never leaks whether an email exists (`401` on both unknown email and bad password) | `test_api_login_missing_body`, `test_api_login_invalid_json`, `test_api_login_invalid_payloads_return_400` — **PASSED** |
| **JWT-02** | `app/decorators.py` | `token_required()` | Used `token.replace('Bearer ', '')` | Treated `Authorization` as a raw string instead of parsing `<scheme> <token>` | Accepted headers without `Bearer ` prefix, ignored extra space-separated values, or mishandled empty tokens | Split stripped header on whitespace; required `len(parts) == 2`, case-insensitive `bearer` scheme, and non-empty token | Matches RFC 6750 Bearer syntax strictly while handling standard HTTP scheme capitalization | `test_api_tasks_malformed_auth_headers_rejected`, `test_api_tasks_accepts_case_insensitive_bearer_scheme` — **PASSED** |
| **JWT-03** | `app/decorators.py` | `token_required()` | `payload['user_id']` accessed directly; `exp` not required in `jwt.decode` | Assumed every valid signature contained integer `user_id` and `exp` | Missing `user_id` raised `KeyError` (500); tokens without `exp` stayed valid forever; string/bool `user_id` (`True` == `1` in Python) passed type checks | Passed `options={'require': ['exp', 'user_id']}` to `jwt.decode(..., algorithms=['HS256'])`; validated `not isinstance(user_id, bool) and isinstance(user_id, int)` | PyJWT enforces required claims cleanly under `InvalidTokenError`, and explicit `bool`/`int` check closes Python's `isinstance(True, int)` pitfall | `test_api_tasks_missing_claims_rejected`, `test_api_tasks_invalid_user_id_type_rejected`, `test_api_tasks_expired_token_rejected`, `test_api_tasks_invalid_and_tampered_tokens_rejected` — **PASSED** |
| **JWT-04** | `app/decorators.py` | `token_required()` | Accepted tokens for deleted user IDs | Stateless JWT remained valid until `exp` even after the user row was deleted | Deleted accounts could still invoke protected endpoints until token expiry | Added `user = db.session.get(User, user_id)` check and returned `401` if `None` | One fast primary-key lookup ensures deleted users are immediately locked out; trade-off is 1 DB query per API request | `test_api_tasks_deleted_user_token_rejected` — **PASSED** |
| **JWT-05** | `app/api_auth.py` | `api_login()` | Used `datetime.utcnow() + timedelta(hours=1)` | Legacy naive UTC call deprecated in Python 3.12+ (project venv runs Python 3.14.0) | Generates deprecation warnings and risks naive/aware datetime mismatches | Switched to `datetime.now(timezone.utc)` and added `iat` alongside `exp` | PyJWT natively encodes timezone-aware UTC `datetime` objects into standard Unix timestamps | `test_api_login_valid_credentials_and_whitespace_email` — **PASSED** (0 JWT datetime warnings) |
| **JWT-06** | `app/api_auth.py` | `api_get_tasks()` | Filtered `is_deleted=False` only | Migration `f9b7515d073c` added `task.is_deleted` as `nullable=True` without backfilling | 5 legacy tasks in `instance/taskmanager.db` have `is_deleted IS NULL` and were silently excluded from `/api/tasks` | Filtered `or_(Task.is_deleted.is_(False), Task.is_deleted.is_(None))` and kept `is_archived` unfiltered (matching web UI) | Preserves backward compatibility with pre-migration rows on both SQLite and PostgreSQL without altering production data | `test_api_tasks_isolation_deleted_null_and_archived_behavior` — **PASSED** |
| **JWT-07** | `app/api_auth.py`, `app/decorators.py` | `SECRET_KEY` check | Directly passed `current_app.config['SECRET_KEY']` to PyJWT | Assumed `.env` always defines `SECRET_KEY` | Missing `SECRET_KEY` (`None`) raises PyJWT/Flask errors or leaks tracebacks | Guarded with `if not secret_key: return jsonify({'error': 'Server configuration error'}), 500` | Fails safely with consistent JSON and no secret or traceback leakage | `test_api_login_and_tasks_missing_secret_key_returns_500` — **PASSED** |
| **DB-01** | `app/models.py`, `migrations/versions/25308b52d7d6_*.py` | `User.password` | Column was `String(120)` while Werkzeug `scrypt` hashes in `instance/taskmanager.db` are 162 chars | SQLite ignores `VARCHAR(120)` limits, hiding the mismatch locally | PostgreSQL (`Render`) enforces `VARCHAR(120)` and rejects registration/password updates with truncation errors | Kept `db.String(255)` in `app/models.py` and generated Alembic migration `25308b52d7d6` (`VARCHAR(120)` → `String(255)`) | Model edits alone do not alter existing database tables; Alembic migration ensures Render PostgreSQL and local SQLite stay in sync | Verified via `flask db migrate` detection & `test_register_and_login_web_flow` — **PASSED** |
| **WEB-01** | `app/__init__.py`, HTML templates | Global CSRF & `api_auth` | `CSRFProtect` was not initialized globally; only `TaskForm` had CSRF tokens | Flask-WTF `TaskForm` had per-form CSRF, leaving login/register/settings/category forms unprotected | Web auth and settings forms were vulnerable to Cross-Site Request Forgery | Initialized `CSRFProtect(app)`, added `{{ csrf_token() }}` to `login.html`, `register.html`, `settings.html`, `tasks/index.html`, and called `csrf.exempt(api_auth)` | Protects all cookie-authenticated web forms while safely exempting stateless JSON/Bearer API routes | `test_csrf_enforced_on_web_login_and_logout`, `test_api_login_exempt_from_csrf_when_csrf_enabled` — **PASSED** |
| **WEB-02** | `app/auth/routes.py`, `base.html`, `settings.html` | `logout()` | Logout used HTTP `GET` (`@auth.route('/logout')`) | Implemented as `<a href>` link | Vulnerable to CSRF logout (e.g., external `<img>` forcing user logout) | Changed to `@auth.route('/logout', methods=['POST'])` and updated navbar & settings logout buttons to CSRF-protected POST forms | Prevents third-party GET-triggered logouts while keeping identical UI buttons | `test_logout_requires_post_and_logs_out` — **PASSED** |
| **APP-01** | `app/__init__.py` | `create_app()`, `load_user()` | `create_app()` lacked `test_config` parameter; `User.query.get()` used legacy API; merge left stray whitespace line | Test support was only on unmerged `feature/pytest-testing` branch | Tests could not safely inject isolated in-memory DB config before `db.init_app(app)` | Added `create_app(test_config=None)` applied before `db.init_app(app)`, replaced `User.query.get` with `db.session.get` + `try/except`, removed stray whitespace | Guarantees test DB isolation and eliminates SQLAlchemy 2.0 `Query.get()` warnings | Full 52-test suite — **PASSED** |

---

## C. Before-and-After Explanations

### 1. Login Request Validation (`app/api_auth.py`)
- **Before:**
  ```python
  data = request.get_json()
  email = data.get('email')
  password = data.get('password')
  ```
  If the client sent empty body, malformed JSON, or `[1, 2]`, `data` was `None` or a `list`, raising `AttributeError` or `415`.
- **After:**
  ```python
  data = request.get_json(silent=True)
  if data is None or not isinstance(data, dict):
      return jsonify({'error': 'Request body must be a valid JSON object'}), 400
  email = data.get('email')
  password = data.get('password')
  if not isinstance(email, str) or not isinstance(password, str):
      return jsonify({'error': 'Email and password must be strings'}), 400
  email = email.strip()
  if not email or not password:
      return jsonify({'error': 'Email and password are required'}), 400
  ```
- **Why it prevents the bug:** `silent=True` returns `None` instead of crashing on malformed JSON, `isinstance(..., dict)` rejects arrays/primitives, and strict `str` checks prevent silent type conversion before querying the database.

### 2. Strict Authorization Header & Claim Validation (`app/decorators.py`)
- **Before:**
  ```python
  token = token.replace('Bearer ', '')
  payload = jwt.decode(token, current_app.config['SECRET_KEY'], algorithms=['HS256'])
  current_user_id = payload['user_id']
  ```
- **After:**
  ```python
  parts = auth_header.strip().split()
  if len(parts) != 2 or parts[0].lower() != 'bearer' or not parts[1]:
      return jsonify({'error': 'Invalid authorization header'}), 401
  payload = jwt.decode(
      parts[1], secret_key, algorithms=['HS256'], options={'require': ['exp', 'user_id']}
  )
  user_id = payload.get('user_id')
  if isinstance(user_id, bool) or not isinstance(user_id, int):
      return jsonify({'error': 'Invalid token payload'}), 401
  user = db.session.get(User, user_id)
  if user is None:
      return jsonify({'error': 'User not found'}), 401
  ```
- **Why it prevents the bug:** Rejects missing/incorrect schemes (`Basic`), extra tokens, missing `exp`/`user_id` claims, boolean/string `user_id` values, and deleted user accounts.

### 3. Legacy `is_deleted = NULL` & `is_archived` Decision (`app/api_auth.py`)
- **Inspection finding:** In `instance/taskmanager.db`, 5 of 14 tasks have `is_deleted IS NULL` (from before migration `f9b7515d073c`) and 9 have `is_archived IS NULL`. Furthermore, `is_archived` is not filtered or displayed anywhere in the web app (`/tasks/`, `/dashboard/`, `/auth/profile`).
- **Fix & Decision:** `GET /api/tasks` uses `or_(Task.is_deleted.is_(False), Task.is_deleted.is_(None))` so legacy tasks are not lost, and intentionally leaves `is_archived` unfiltered to stay consistent with the web UI.

### 4. Password Column Migration (`app/models.py` + `migrations/versions/25308b52d7d6_*.py`)
- **Inspection finding:** All 6 existing users in `instance/taskmanager.db` use `scrypt:32768:8:1$...` hashes of length **162**, while the DB column was `VARCHAR(120)`.
- **Why migration was required:** Updating `app/models.py` (`db.String(255)`) only changes Python metadata; existing SQLite/PostgreSQL tables keep `VARCHAR(120)` until `flask db upgrade` runs migration `25308b52d7d6`.

### 5. Global CSRF + Stateless API Exemption (`app/__init__.py`)
- **Why `csrf.exempt(api_auth)` is safe:** Browser CSRF attacks rely on the browser automatically attaching session cookies to cross-origin requests. `GET /api/tasks` ignores cookies and requires an explicit `Authorization: Bearer <token>` header, and `POST /api/login` returns a JSON token without setting a session cookie (cross-origin JS cannot read JSON responses due to Same-Origin Policy). Normal web forms (`login`, `register`, `settings`, `logout`, `add_category`, `add`, `edit`) all enforce CSRF tokens.

---

## D. Security Review

| Security Area | Status | Notes |
|---|---|---|
| Login input validation | **Fixed** | Strict JSON object & string validation; `400` on malformed input, uniform `401` on bad credentials |
| Password verification | **Verified — no change needed** | Consistent `werkzeug.security.check_password_hash` (`scrypt`) across web & API; DB column length fixed via migration |
| JWT signature verification | **Fixed** | Explicitly enforces `algorithms=['HS256']`; rejects tampered/wrong-secret tokens |
| JWT expiration | **Fixed** | Uses `datetime.now(timezone.utc)` + `exp` required by `jwt.decode` |
| Authorization header parsing | **Fixed** | Strict 2-part case-insensitive `Bearer <token>` parsing |
| User existence validation | **Fixed** | Verifies `db.session.get(User, user_id)` in `@token_required` |
| Task ownership isolation | **Fixed** | Scopes strictly to `Task.user_id == current_user_id` from JWT; ignores URL/body `user_id`; includes legacy `is_deleted IS NULL` |
| CSRF behavior | **Fixed** | Global `CSRFProtect` enabled; all web forms + `POST /auth/logout` protected; stateless `api_auth` safely exempted |
| Secret management | **Fixed** | `.env` remains ignored/untracked; tests inject a 40-char test `SECRET_KEY`; missing `SECRET_KEY` returns safe `500` JSON |
| Error handling | **Fixed** | Catches specific PyJWT errors; no broad `except Exception`; no secret or traceback leakage |

---

## E. Test Report

- **Test command executed:** `.\venv\Scripts\pytest.exe -v`
- **Total tests collected:** `52`
- **Passed:** `52`
- **Failed:** `0`
- **Skipped:** `0`
- **Environment notes:** Tests run in `Python 3.14.0` (`pytest 9.1.1`) against an isolated `sqlite:///:memory:` database with `SECRET_KEY` set to a 40-byte test key. Remaining 41 warnings come strictly from pre-existing `datetime.utcnow()` calls in `app/models.py` and `app/dashboard/routes.py` (outside JWT scope).
- **Important regression & security tests added:**
  - `app/tests/test_jwt_auth.py`: 41 test cases (login validation matrix, unknown email vs wrong password parity, CSRF exemption check, Bearer header parsing, case-insensitive scheme, expired/tampered/missing-claim/bad-`user_id` tokens, deleted-user token rejection, ownership isolation, `is_deleted=True/False/None` and `is_archived` behavior, missing `SECRET_KEY` guard).
  - `app/tests/test_routes.py`: 11 test cases (web register/login, `POST`-only logout, CSRF enforcement on login & logout, task add/edit/delete & cross-user ownership isolation).

---

## F. Changed Files

| File | Change Type | What Changed & Why |
|---|---|---|
| `app/__init__.py` | Modified | Added `test_config=None` for isolated tests, enabled global `CSRFProtect`, exempted `api_auth`, updated `load_user` to `db.session.get`, removed stray merge whitespace |
| `app/api_auth.py` | Modified | Added `SECRET_KEY` guard, strict JSON/type validation, `datetime.now(timezone.utc)`, `iat` claim, `NULL`-safe `is_deleted` filtering, deterministic ordering |
| `app/decorators.py` | Modified | Enforced strict `Bearer` parsing, required `exp` & `user_id` claims, validated `int` (non-`bool`) `user_id`, verified user existence in DB |
| `app/models.py` | Modified (preserved) | `User.password` updated from `String(120)` to `String(255)` for 162-char `scrypt` hashes |
| `migrations/versions/25308b52d7d6_increase_user_password_column_length_to_.py` | Added | Alembic migration altering `user.password` from `VARCHAR(120)` to `String(255)` |
| `app/auth/routes.py` | Modified | Changed `/auth/logout` from `GET` to `POST` |
| `app/templates/base.html` | Modified | Converted navbar Logout link to CSRF-protected `POST` form |
| `app/templates/auth/settings.html` | Modified | Added `csrf_token` to username/password forms; converted Danger Zone logout link to `POST` form |
| `app/templates/auth/login.html` | Modified | Added `csrf_token` hidden input |
| `app/templates/auth/register.html` | Modified | Added `csrf_token` hidden input |
| `app/templates/tasks/index.html` | Modified | Added `csrf_token` hidden input to `add_category` form |
| `requirements.txt` | Modified | Added `pytest==9.1.1` |
| `app/tests/__init__.py`, `conftest.py`, `test_routes.py`, `test_jwt_auth.py` | Added | Isolated test fixtures + 52 regression & JWT security tests |
| `JWT_BUG_FIX_REPORT.md` | Added | This detailed audit and fix report |

---

## G. Remaining Issues (Outside JWT Hardening Scope)

1. **Apply DB migration locally & on Render:** `flask db upgrade` has **not** been executed on `instance/taskmanager.db` or production yet (per safety rules). Run `flask db upgrade` locally and ensure Render runs `flask db upgrade` during deploy so `user.password` becomes `VARCHAR(255)`.
2. **Pre-existing `tasks.index` & `profile` bugs (not in JWT scope):**
   - `app/tasks/routes.py` `index()` still does not filter `is_deleted=False`, and `complete`/`delete`/`toggle_hide`/`delete_category` still use `GET`.
   - `app/auth/routes.py` `profile()` still counts hidden tasks.
   - `app/auth/settings.html` "Logout all sessions" text still only logs out the current browser session.
3. **`datetime.utcnow()` warnings in `models.py` & `dashboard/routes.py`:** Still emit deprecation warnings on Python 3.14; left untouched to avoid unrelated schema/dashboard changes.
4. **Future JWT enhancements (Phase 9):** Rate limiting on `/api/login`, refresh tokens / token revocation, and case-insensitive email normalization across both web and API registration/login.

---

## H. Git Status

- **Bug-fix branch:** `fix/jwt-auth-hardening`
- **Starting commit:** `2d6701d` (`merge: integrate JWT authentication`)
- **Current commit:** Uncommitted working-tree changes only (no commit, merge, or push performed)
- **All tests passed:** Yes (`52 passed, 0 failed`)
- **Confirmation:** No merge into `integration/branch-consolidation` or `main` was performed.
