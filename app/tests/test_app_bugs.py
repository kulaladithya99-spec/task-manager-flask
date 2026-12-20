from datetime import date, timedelta
import re
from werkzeug.security import generate_password_hash

from app.models import Category, Task, User, db


def _register_and_login(client, username='appuser', email='app@example.com', password='password123'):
    with client.application.app_context():
        user = User(
            username=username,
            email=email.lower(),
            password=generate_password_hash(password),
        )
        db.session.add(user)
        db.session.commit()
        user_id = user.id

    client.post(
        '/auth/login',
        data={'email': email, 'password': password},
        follow_redirects=True,
    )
    return user_id


def test_tasks_index_excludes_hidden_and_includes_legacy_null_tasks(client):
    user_id = _register_and_login(client)
    with client.application.app_context():
        db.session.add_all([
            Task(title='Visible Active', priority='medium', user_id=user_id, is_deleted=False),
            Task(title='Legacy Null', priority='low', user_id=user_id, is_deleted=None),
            Task(title='Hidden Secret', priority='high', user_id=user_id, is_deleted=True),
        ])
        db.session.commit()

    res = client.get('/tasks/')
    assert res.status_code == 200
    assert b'Visible Active' in res.data
    assert b'Legacy Null' in res.data
    assert b'Hidden Secret' not in res.data
    assert b'2 tasks' in res.data


def test_tasks_index_invalid_category_id_does_not_crash(client):
    user_id = _register_and_login(client)
    with client.application.app_context():
        db.session.add(Task(title='Sample Task', priority='low', user_id=user_id))
        db.session.commit()

    for bad in ('abc', '', 'not-an-int'):
        res = client.get(f'/tasks/?category_id={bad}')
        assert res.status_code == 200
        assert b'Sample Task' in res.data


def test_tasks_index_pagination_total_and_empty_hides_page_1_of_0(client):
    user_id = _register_and_login(client)

    empty_res = client.get('/tasks/')
    assert empty_res.status_code == 200
    assert b'Page 1 of 0' not in empty_res.data
    assert b'0 tasks' in empty_res.data

    with client.application.app_context():
        for idx in range(7):
            db.session.add(Task(title=f'Task {idx}', priority='medium', user_id=user_id))
        db.session.commit()

    page1 = client.get('/tasks/?page=1')
    assert page1.status_code == 200
    assert b'7 tasks' in page1.data
    assert b'Page 1 of 2' in page1.data

    # Out-of-range page clamps to last page instead of showing empty state
    page99 = client.get('/tasks/?page=99')
    assert page99.status_code == 200
    assert b'Page 2 of 2' in page99.data
    assert b'No tasks found' not in page99.data


def test_tasks_search_escapes_sql_like_wildcards(client):
    user_id = _register_and_login(client)
    with client.application.app_context():
        db.session.add_all([
            Task(title='100% Complete', priority='high', user_id=user_id),
            Task(title='Regular Task', priority='low', user_id=user_id),
        ])
        db.session.commit()

    res = client.get('/tasks/?search=%25')
    assert res.status_code == 200
    assert b'100% Complete' in res.data
    assert b'Regular Task' not in res.data


def test_state_changing_task_and_category_routes_require_post(client):
    user_id = _register_and_login(client)
    with client.application.app_context():
        cat = Category(name='Work', user_id=user_id)
        db.session.add(cat)
        db.session.flush()
        task = Task(title='Secure Task', priority='medium', user_id=user_id, category_id=cat.id)
        db.session.add(task)
        db.session.commit()
        task_id, cat_id = task.id, cat.id

    assert client.get(f'/tasks/complete/{task_id}').status_code == 405
    assert client.get(f'/tasks/delete/{task_id}').status_code == 405
    assert client.get(f'/tasks/toggle_hide/{task_id}').status_code == 405
    assert client.get(f'/tasks/category/delete/{cat_id}').status_code == 405


def test_hide_unhide_and_delete_from_hidden_redirects_properly(client):
    user_id = _register_and_login(client)
    with client.application.app_context():
        task = Task(title='Hideable Task', priority='medium', user_id=user_id, is_deleted=None)
        db.session.add(task)
        db.session.commit()
        task_id = task.id

    # Hide task (handles None -> True)
    hide_res = client.post(f'/tasks/toggle_hide/{task_id}', follow_redirects=False)
    assert hide_res.status_code == 302
    assert hide_res.location.endswith('/tasks/')

    hidden_page = client.get('/tasks/hidden')
    assert b'Hideable Task' in hidden_page.data

    # Delete while hidden redirects back to /tasks/hidden
    del_res = client.post(f'/tasks/delete/{task_id}', follow_redirects=False)
    assert del_res.status_code == 302
    assert del_res.location.endswith('/tasks/hidden')


def test_dashboard_and_profile_exclude_hidden_and_include_null_tasks(client):
    user_id = _register_and_login(client)
    yesterday = date.today() - timedelta(days=1)

    with client.application.app_context():
        cat = Category(name='School', user_id=user_id)
        db.session.add(cat)
        db.session.flush()
        db.session.add_all([
            Task(title='Done Task', done=True, user_id=user_id, category_id=cat.id, is_deleted=False),
            Task(title='Legacy Overdue', done=False, due_date=yesterday, user_id=user_id, category_id=cat.id, is_deleted=None),
            Task(title='Hidden In School', done=False, user_id=user_id, category_id=cat.id, is_deleted=True),
        ])
        db.session.commit()

    dash = client.get('/')
    assert dash.status_code == 200
    assert b'1 of 2 tasks completed' in dash.data
    assert b'50%' in dash.data
    assert b'2 tasks' in dash.data
    assert b'Hidden In School' not in dash.data

    prof = client.get('/auth/profile')
    assert prof.status_code == 200
    # Total=2, Completed=1, Pending=1 (must exclude Hidden In School)
    assert re.search(rb'>\s*2\s*</div>\s*<div[^>]*>Total</div>', prof.data)
    assert re.search(rb'>\s*1\s*</div>\s*<div[^>]*>Completed</div>', prof.data)
    assert re.search(rb'>\s*1\s*</div>\s*<div[^>]*>Pending</div>', prof.data)


def test_category_length_limit_and_case_insensitive_duplicate(client):
    _register_and_login(client)

    too_long = 'x' * 51
    long_res = client.post('/tasks/category/add', data={'name': too_long}, follow_redirects=True)
    assert b'50 characters or fewer' in long_res.data

    ok_res = client.post('/tasks/category/add', data={'name': 'Personal'}, follow_redirects=True)
    assert b'Category &#34;Personal&#34; created!' in ok_res.data

    dup_res = client.post('/tasks/category/add', data={'name': 'personal'}, follow_redirects=True)
    assert b'Category already exists.' in dup_res.data


def test_register_email_lowercase_and_length_validation(client):
    long_res = client.post(
        '/auth/register',
        data={
            'username': 'u' * 81,
            'email': 'long@example.com',
            'password': 'password123',
            'confirm': 'password123',
        },
        follow_redirects=True,
    )
    assert b'80 characters or fewer' in long_res.data

    reg_res = client.post(
        '/auth/register',
        data={
            'username': 'MixedCase',
            'email': 'Mixed@Example.COM',
            'password': 'password123',
            'confirm': 'password123',
        },
        follow_redirects=True,
    )
    assert b'Account created!' in reg_res.data

    # Duplicate email with different case must be rejected
    dup_res = client.post(
        '/auth/register',
        data={
            'username': 'OtherUser',
            'email': 'mixed@example.com',
            'password': 'password123',
            'confirm': 'password123',
        },
        follow_redirects=True,
    )
    assert b'Email already registered.' in dup_res.data

    # Case-insensitive login succeeds
    login_res = client.post(
        '/auth/login',
        data={'email': 'MIXED@example.com', 'password': 'password123'},
        follow_redirects=True,
    )
    assert b'Welcome back, MixedCase!' in login_res.data


def test_login_safe_next_redirect_and_blocks_open_redirect(client):
    with client.application.app_context():
        user = User(
            username='nextuser',
            email='next@example.com',
            password=generate_password_hash('pass123'),
        )
        db.session.add(user)
        db.session.commit()

    safe_res = client.post(
        '/auth/login?next=/tasks/add',
        data={'email': 'next@example.com', 'password': 'pass123'},
        follow_redirects=False,
    )
    assert safe_res.status_code == 302
    assert safe_res.location.endswith('/tasks/add')

    client.post('/auth/logout', follow_redirects=True)

    evil_res = client.post(
        '/auth/login?next=https://evil.example/phish',
        data={'email': 'next@example.com', 'password': 'pass123'},
        follow_redirects=False,
    )
    assert evil_res.status_code == 302
    assert evil_res.location.endswith('/')


def test_settings_unchanged_username_and_length_validation(client):
    _register_and_login(client, username='steadyname', email='steady@example.com')

    same_res = client.post(
        '/auth/settings',
        data={'action': 'username', 'username': 'steadyname'},
        follow_redirects=True,
    )
    assert b'No changes made to username.' in same_res.data
    assert b'Username already taken.' not in same_res.data

    long_res = client.post(
        '/auth/settings',
        data={'action': 'username', 'username': 'a' * 81},
        follow_redirects=True,
    )
    assert b'80 characters or fewer' in long_res.data


def test_add_and_edit_task_render_non_title_field_errors(client):
    user_id = _register_and_login(client)
    with client.application.app_context():
        task = Task(title='Valid Task', priority='low', user_id=user_id)
        db.session.add(task)
        db.session.commit()
        task_id = task.id

    add_res = client.post(
        '/tasks/add',
        data={
            'title': 'Valid',
            'description': 'd' * 1001,
            'priority': 'medium',
            'due_date': 'not-a-date',
            'category_id': '0',
        },
        follow_redirects=True,
    )
    assert add_res.status_code == 200
    assert b'Field cannot be longer than 1000 characters.' in add_res.data
    assert b'Not a valid date value.' in add_res.data

    edit_res = client.post(
        f'/tasks/edit/{task_id}',
        data={
            'title': 'Valid',
            'description': 'ok',
            'priority': 'invalid-priority',
            'category_id': '0',
        },
        follow_redirects=True,
    )
    assert edit_res.status_code == 200
    assert b'Not a valid choice.' in edit_res.data


def test_welcome_page_auth_state_links_and_hide_unhide_flash_and_a11y(client):
    anon_welcome = client.get('/welcome')
    assert anon_welcome.status_code == 200
    assert b'Log in' in anon_welcome.data
    assert b'Sign up' in anon_welcome.data
    assert b'Go to Dashboard' not in anon_welcome.data

    user_id = _register_and_login(client)
    with client.application.app_context():
        task = Task(title='Flash Hide Task', priority='low', user_id=user_id, is_deleted=False)
        db.session.add(task)
        db.session.commit()
        task_id = task.id

    authed_welcome = client.get('/welcome')
    assert authed_welcome.status_code == 200
    assert b'Go to Dashboard' in authed_welcome.data
    assert b'Log in' not in authed_welcome.data

    hide_res = client.post(f'/tasks/toggle_hide/{task_id}', follow_redirects=True)
    assert hide_res.status_code == 200
    assert b'Task hidden.' in hide_res.data

    restore_res = client.post(f'/tasks/toggle_hide/{task_id}', follow_redirects=True)
    assert restore_res.status_code == 200
    assert b'Task restored.' in restore_res.data

    tasks_page = client.get('/tasks/')
    assert b'required maxlength="50"' in tasks_page.data

    settings_page = client.get('/auth/settings')
    assert b'for="username"' in settings_page.data
    assert b'id="username"' in settings_page.data
    assert b'for="current_password"' in settings_page.data
    assert b'id="current_password"' in settings_page.data
