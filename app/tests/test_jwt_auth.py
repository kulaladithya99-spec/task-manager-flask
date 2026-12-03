from datetime import datetime, timedelta, timezone
import jwt
import pytest
from werkzeug.security import generate_password_hash

from app.models import Task, User, db


def _create_user(app, username='jwtuser', email='jwt@example.com', password='jwtpass123'):
    with app.app_context():
        user = User(
            username=username,
            email=email,
            password=generate_password_hash(password),
        )
        db.session.add(user)
        db.session.commit()
        return user.id


def _make_token(app, payload, secret=None, algorithm='HS256'):
    key = secret if secret is not None else app.config['SECRET_KEY']
    return jwt.encode(payload, key, algorithm=algorithm)


# ── Login tests ───────────────────────────────────────────────────────────────

def test_api_login_valid_credentials_and_whitespace_email(client):
    user_id = _create_user(client.application)

    res = client.post(
        '/api/login',
        json={'email': '  jwt@example.com  ', 'password': 'jwtpass123'},
    )
    assert res.status_code == 200
    body = res.get_json()
    assert 'token' in body

    decoded = jwt.decode(
        body['token'],
        client.application.config['SECRET_KEY'],
        algorithms=['HS256'],
    )
    assert decoded['user_id'] == user_id
    assert 'exp' in decoded
    assert 'iat' in decoded


def test_api_login_incorrect_password_and_unknown_email_same_response(client):
    _create_user(client.application)

    wrong_pw = client.post(
        '/api/login',
        json={'email': 'jwt@example.com', 'password': 'wrongpassword'},
    )
    unknown_email = client.post(
        '/api/login',
        json={'email': 'missing@example.com', 'password': 'jwtpass123'},
    )

    assert wrong_pw.status_code == 401
    assert unknown_email.status_code == 401
    assert wrong_pw.get_json() == unknown_email.get_json() == {'error': 'Invalid credentials'}


def test_api_login_missing_body(client):
    res = client.post('/api/login')
    assert res.status_code == 400
    assert 'error' in res.get_json()


def test_api_login_invalid_json(client):
    res = client.post(
        '/api/login',
        data='{bad-json',
        content_type='application/json',
    )
    assert res.status_code == 400
    assert 'error' in res.get_json()


@pytest.mark.parametrize(
    'payload',
    [
        {},
        {'password': 'jwtpass123'},
        {'email': 'jwt@example.com'},
        {'email': '', 'password': 'jwtpass123'},
        {'email': '   ', 'password': 'jwtpass123'},
        {'email': 'jwt@example.com', 'password': ''},
        {'email': 123, 'password': 'jwtpass123'},
        {'email': 'jwt@example.com', 'password': 123},
        {'email': ['jwt@example.com'], 'password': 'jwtpass123'},
        {'email': 'jwt@example.com', 'password': True},
        {'email': None, 'password': 'jwtpass123'},
        ['jwt@example.com', 'jwtpass123'],
        'just-a-string',
        42,
    ],
)
def test_api_login_invalid_payloads_return_400(client, payload):
    res = client.post('/api/login', json=payload)
    assert res.status_code == 400
    assert 'error' in res.get_json()


def test_api_login_exempt_from_csrf_when_csrf_enabled(csrf_client):
    _create_user(csrf_client.application)

    res = csrf_client.post(
        '/api/login',
        json={'email': 'jwt@example.com', 'password': 'jwtpass123'},
    )
    assert res.status_code == 200
    assert 'token' in res.get_json()


# ── Authorization header & JWT verification tests ─────────────────────────────

def test_api_tasks_missing_auth_header(client):
    res = client.get('/api/tasks')
    assert res.status_code == 401
    assert res.get_json() == {'error': 'Token is missing'}


@pytest.mark.parametrize(
    'header_value',
    [
        '',
        '   ',
        'rawtokenwithoutscheme',
        'Basic dXNlcjpwYXNz',
        'Token some-token',
        'Bearer',
        'Bearer   ',
        'Bearer token1 token2',
    ],
)
def test_api_tasks_malformed_auth_headers_rejected(client, header_value):
    res = client.get('/api/tasks', headers={'Authorization': header_value})
    assert res.status_code == 401
    assert 'error' in res.get_json()


def test_api_tasks_accepts_case_insensitive_bearer_scheme(client):
    _create_user(client.application)
    login_res = client.post(
        '/api/login',
        json={'email': 'jwt@example.com', 'password': 'jwtpass123'},
    )
    token = login_res.get_json()['token']

    for scheme in ('Bearer', 'bearer', 'BEARER'):
        res = client.get('/api/tasks', headers={'Authorization': f'{scheme} {token}'})
        assert res.status_code == 200


def test_api_tasks_expired_token_rejected(client):
    user_id = _create_user(client.application)
    expired_token = _make_token(
        client.application,
        {
            'user_id': user_id,
            'exp': datetime.now(timezone.utc) - timedelta(minutes=5),
        },
    )

    res = client.get('/api/tasks', headers={'Authorization': f'Bearer {expired_token}'})
    assert res.status_code == 401
    assert res.get_json() == {'error': 'Token expired'}


def test_api_tasks_invalid_and_tampered_tokens_rejected(client):
    user_id = _create_user(client.application)

    bad_syntax = client.get('/api/tasks', headers={'Authorization': 'Bearer not.a.jwt'})
    assert bad_syntax.status_code == 401
    assert bad_syntax.get_json() == {'error': 'Invalid token'}

    wrong_secret = _make_token(
        client.application,
        {
            'user_id': user_id,
            'exp': datetime.now(timezone.utc) + timedelta(hours=1),
        },
        secret='wrong-secret-key-at-least-32-bytes-long',
    )
    wrong_sig = client.get('/api/tasks', headers={'Authorization': f'Bearer {wrong_secret}'})
    assert wrong_sig.status_code == 401
    assert wrong_sig.get_json() == {'error': 'Invalid token'}

    valid_token = _make_token(
        client.application,
        {
            'user_id': user_id,
            'exp': datetime.now(timezone.utc) + timedelta(hours=1),
        },
    )
    header, payload_b64, sig = valid_token.split('.')
    tampered = f'{header}.{payload_b64}x.{sig}'
    tampered_res = client.get('/api/tasks', headers={'Authorization': f'Bearer {tampered}'})
    assert tampered_res.status_code == 401
    assert tampered_res.get_json() == {'error': 'Invalid token'}


def test_api_tasks_missing_claims_rejected(client):
    user_id = _create_user(client.application)

    no_user_id = _make_token(
        client.application,
        {'exp': datetime.now(timezone.utc) + timedelta(hours=1)},
    )
    res_no_uid = client.get('/api/tasks', headers={'Authorization': f'Bearer {no_user_id}'})
    assert res_no_uid.status_code == 401

    no_exp = _make_token(client.application, {'user_id': user_id})
    res_no_exp = client.get('/api/tasks', headers={'Authorization': f'Bearer {no_exp}'})
    assert res_no_exp.status_code == 401


@pytest.mark.parametrize('bad_user_id', ['1', None, True, False, [1], {'id': 1}])
def test_api_tasks_invalid_user_id_type_rejected(client, bad_user_id):
    token = _make_token(
        client.application,
        {
            'user_id': bad_user_id,
            'exp': datetime.now(timezone.utc) + timedelta(hours=1),
        },
    )
    res = client.get('/api/tasks', headers={'Authorization': f'Bearer {token}'})
    assert res.status_code == 401
    assert 'error' in res.get_json()


def test_api_tasks_deleted_user_token_rejected(client):
    user_id = _create_user(client.application)
    token = client.post(
        '/api/login',
        json={'email': 'jwt@example.com', 'password': 'jwtpass123'},
    ).get_json()['token']

    with client.application.app_context():
        user = db.session.get(User, user_id)
        db.session.delete(user)
        db.session.commit()

    res = client.get('/api/tasks', headers={'Authorization': f'Bearer {token}'})
    assert res.status_code == 401
    assert res.get_json() == {'error': 'User not found'}


# ── Task endpoint isolation & flag filtering tests ────────────────────────────

def test_api_tasks_isolation_deleted_null_and_archived_behavior(client):
    user_a_id = _create_user(client.application, username='usera', email='a@example.com', password='passA123')
    user_b_id = _create_user(client.application, username='userb', email='b@example.com', password='passB123')

    with client.application.app_context():
        t_active = Task(title='Active Task', priority='high', user_id=user_a_id, is_deleted=False, is_archived=False)
        t_legacy_null = Task(title='Legacy Null Task', priority='low', user_id=user_a_id, is_deleted=None, is_archived=None)
        t_archived = Task(title='Archived Task', priority='medium', user_id=user_a_id, is_deleted=False, is_archived=True)
        t_hidden = Task(title='Hidden Task', priority='low', user_id=user_a_id, is_deleted=True, is_archived=False)
        t_other = Task(title='Other User Task', priority='high', user_id=user_b_id, is_deleted=False, is_archived=False)
        db.session.add_all([t_active, t_legacy_null, t_archived, t_hidden, t_other])
        db.session.commit()

    token_a = client.post(
        '/api/login',
        json={'email': 'a@example.com', 'password': 'passA123'},
    ).get_json()['token']

    # Even if user_id query param is supplied, user A only receives user A's non-deleted tasks
    res = client.get(
        f'/api/tasks?user_id={user_b_id}',
        headers={'Authorization': f'Bearer {token_a}'},
    )
    assert res.status_code == 200
    titles = {item['title'] for item in res.get_json()}

    assert 'Active Task' in titles
    assert 'Legacy Null Task' in titles
    assert 'Archived Task' in titles
    assert 'Hidden Task' not in titles
    assert 'Other User Task' not in titles


def test_api_login_and_tasks_missing_secret_key_returns_500(client):
    _create_user(client.application)
    client.application.config['SECRET_KEY'] = None

    login_res = client.post(
        '/api/login',
        json={'email': 'jwt@example.com', 'password': 'jwtpass123'},
    )
    assert login_res.status_code == 500
    assert login_res.get_json() == {'error': 'Server configuration error'}

    tasks_res = client.get(
        '/api/tasks',
        headers={'Authorization': 'Bearer some.fake.token'},
    )
    assert tasks_res.status_code == 500
    assert tasks_res.get_json() == {'error': 'Server configuration error'}
