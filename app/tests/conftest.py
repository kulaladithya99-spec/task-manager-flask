import pytest
from app import create_app, db


@pytest.fixture
def client():
    test_config = {
        'TESTING': True,
        'SECRET_KEY': 'test-secret-key-at-least-32-bytes-long',
        'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
        'WTF_CSRF_ENABLED': False,
    }
    app = create_app(test_config=test_config)

    with app.test_client() as client:
        with app.app_context():
            db.create_all()
        yield client
        with app.app_context():
            db.session.remove()
            db.drop_all()


@pytest.fixture
def csrf_client():
    test_config = {
        'TESTING': True,
        'SECRET_KEY': 'test-secret-key-at-least-32-bytes-long',
        'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
        'WTF_CSRF_ENABLED': True,
    }
    app = create_app(test_config=test_config)

    with app.test_client() as client:
        with app.app_context():
            db.create_all()
        yield client
        with app.app_context():
            db.session.remove()
            db.drop_all()
