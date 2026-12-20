import re
from werkzeug.security import generate_password_hash

from app.models import Task, User, db


def _extract_csrf_token(html_bytes):
    match = re.search(
        rb'name="csrf_token"\s+(?:type="hidden"\s+)?value="([^"]+)"',
        html_bytes,
    )
    if not match:
        match = re.search(
            rb'value="([^"]+)"\s+name="csrf_token"',
            html_bytes,
        )
    assert match is not None, 'Expected csrf_token hidden input in HTML'
    return match.group(1).decode('utf-8')


def test_login_page_loads(client):
    response = client.get('/auth/login')
    assert response.status_code == 200


def test_register_and_login_web_flow(client):
    reg_res = client.post(
        '/auth/register',
        data={
            'username': 'newuser',
            'email': 'newuser@example.com',
            'password': 'password123',
            'confirm': 'password123',
        },
        follow_redirects=True,
    )
    assert reg_res.status_code == 200
    assert b'Account created!' in reg_res.data

    login_res = client.post(
        '/auth/login',
        data={'email': 'newuser@example.com', 'password': 'password123'},
        follow_redirects=True,
    )
    assert login_res.status_code == 200
    assert b'Welcome back' in login_res.data


def test_login_with_valid_credentials(client):
    with client.application.app_context():
        user = User(
            username='testuser',
            email='test@example.com',
            password=generate_password_hash('testpass123'),
        )
        db.session.add(user)
        db.session.commit()

    response = client.post(
        '/auth/login',
        data={'email': 'test@example.com', 'password': 'testpass123'},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b'Welcome back' in response.data


def test_logout_requires_post_and_logs_out(client):
    with client.application.app_context():
        user = User(
            username='logoutuser',
            email='logout@example.com',
            password=generate_password_hash('pass123'),
        )
        db.session.add(user)
        db.session.commit()

    client.post(
        '/auth/login',
        data={'email': 'logout@example.com', 'password': 'pass123'},
        follow_redirects=True,
    )

    get_res = client.get('/auth/logout')
    assert get_res.status_code == 405

    post_res = client.post('/auth/logout', follow_redirects=True)
    assert post_res.status_code == 200
    assert b'You have been logged out.' in post_res.data

    protected_res = client.get('/tasks/')
    assert protected_res.status_code == 302


def test_csrf_enforced_on_web_login_and_logout(csrf_client):
    with csrf_client.application.app_context():
        user = User(
            username='csrfuser',
            email='csrf@example.com',
            password=generate_password_hash('pass123'),
        )
        db.session.add(user)
        db.session.commit()

    # Missing CSRF token must be rejected
    no_csrf = csrf_client.post(
        '/auth/login',
        data={'email': 'csrf@example.com', 'password': 'pass123'},
    )
    assert no_csrf.status_code == 400

    # With CSRF token from login form, login succeeds
    login_page = csrf_client.get('/auth/login')
    login_token = _extract_csrf_token(login_page.data)
    ok_login = csrf_client.post(
        '/auth/login',
        data={
            'csrf_token': login_token,
            'email': 'csrf@example.com',
            'password': 'pass123',
        },
        follow_redirects=True,
    )
    assert ok_login.status_code == 200
    assert b'Welcome back' in ok_login.data

    # Logout without CSRF token is rejected; with token succeeds
    bad_logout = csrf_client.post('/auth/logout')
    assert bad_logout.status_code == 400

    logout_token = _extract_csrf_token(ok_login.data)
    ok_logout = csrf_client.post(
        '/auth/logout',
        data={'csrf_token': logout_token},
        follow_redirects=True,
    )
    assert ok_logout.status_code == 200
    assert b'You have been logged out.' in ok_logout.data


def test_add_task_requires_login(client):
    response = client.get('/tasks/add')
    assert response.status_code == 302


def test_add_task_success(client):
    with client.application.app_context():
        user = User(
            username='adduser',
            email='add@example.com',
            password=generate_password_hash('pass123'),
        )
        db.session.add(user)
        db.session.commit()

    client.post(
        '/auth/login',
        data={'email': 'add@example.com', 'password': 'pass123'},
        follow_redirects=True,
    )

    response = client.post(
        '/tasks/add',
        data={
            'title': 'Write regression tests',
            'description': 'Cover auth and tasks',
            'priority': 'high',
            'category_id': '0',
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b'Task added successfully!' in response.data

    with client.application.app_context():
        saved = Task.query.filter_by(title='Write regression tests').first()
        assert saved is not None
        assert saved.priority == 'high'


def test_add_task_empty_title_fails(client):
    with client.application.app_context():
        user = User(
            username='formtest',
            email='formtest@example.com',
            password=generate_password_hash('pass123'),
        )
        db.session.add(user)
        db.session.commit()

    client.post(
        '/auth/login',
        data={'email': 'formtest@example.com', 'password': 'pass123'},
        follow_redirects=True,
    )

    response = client.post(
        '/tasks/add',
        data={'title': '', 'description': 'test', 'priority': 'medium'},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b'This field is required' in response.data


def test_edit_task_success(client):
    with client.application.app_context():
        user = User(
            username='edituser',
            email='edit@example.com',
            password=generate_password_hash('editpass'),
        )
        db.session.add(user)
        db.session.commit()

        task = Task(
            title='Original Title',
            description='old desc',
            priority='low',
            user_id=user.id,
        )
        db.session.add(task)
        db.session.commit()
        task_id = task.id

    client.post(
        '/auth/login',
        data={'email': 'edit@example.com', 'password': 'editpass'},
        follow_redirects=True,
    )

    response = client.post(
        f'/tasks/edit/{task_id}',
        data={
            'title': 'Updated Title',
            'description': 'new desc',
            'priority': 'high',
            'category_id': '0',
        },
        follow_redirects=True,
    )
    assert response.status_code == 200

    with client.application.app_context():
        updated_task = db.session.get(Task, task_id)
        assert updated_task.title == 'Updated Title'
        assert updated_task.priority == 'high'


def test_edit_task_wrong_user_blocked(client):
    with client.application.app_context():
        user_a = User(
            username='usera',
            email='usera@example.com',
            password=generate_password_hash('passA'),
        )
        user_b = User(
            username='userb',
            email='userb@example.com',
            password=generate_password_hash('passB'),
        )
        db.session.add_all([user_a, user_b])
        db.session.commit()

        task = Task(title='User A Task', priority='low', user_id=user_a.id)
        db.session.add(task)
        db.session.commit()
        task_id = task.id

    client.post(
        '/auth/login',
        data={'email': 'userb@example.com', 'password': 'passB'},
        follow_redirects=True,
    )

    response = client.get(f'/tasks/edit/{task_id}')
    assert response.status_code == 404


def test_delete_task_and_ownership(client):
    with client.application.app_context():
        owner = User(
            username='owner',
            email='owner@example.com',
            password=generate_password_hash('passOwner'),
        )
        other = User(
            username='other',
            email='other@example.com',
            password=generate_password_hash('passOther'),
        )
        db.session.add_all([owner, other])
        db.session.commit()

        task = Task(title='Owner Task', priority='medium', user_id=owner.id)
        db.session.add(task)
        db.session.commit()
        task_id = task.id

    # Other user cannot delete owner's task
    client.post(
        '/auth/login',
        data={'email': 'other@example.com', 'password': 'passOther'},
        follow_redirects=True,
    )
    assert client.get(f'/tasks/delete/{task_id}').status_code == 405
    blocked = client.post(f'/tasks/delete/{task_id}')
    assert blocked.status_code == 404

    client.post('/auth/logout', follow_redirects=True)

    # Owner can delete their own task via POST
    client.post(
        '/auth/login',
        data={'email': 'owner@example.com', 'password': 'passOwner'},
        follow_redirects=True,
    )
    deleted = client.post(f'/tasks/delete/{task_id}', follow_redirects=True)
    assert deleted.status_code == 200
    assert b'Task deleted.' in deleted.data

    with client.application.app_context():
        assert db.session.get(Task, task_id) is None
