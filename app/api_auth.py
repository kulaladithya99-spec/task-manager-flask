from datetime import datetime, timedelta, timezone
from flask import Blueprint, current_app, jsonify, request
import jwt
from sqlalchemy import or_
from werkzeug.security import check_password_hash

from app.decorators import token_required
from app.models import Task, User

api_auth = Blueprint('api_auth', __name__)


@api_auth.route('/api/login', methods=['POST'])
def api_login():
    secret_key = current_app.config.get('SECRET_KEY')
    if not secret_key:
        return jsonify({'error': 'Server configuration error'}), 500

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

    user = User.query.filter_by(email=email).first()

    if user and check_password_hash(user.password, password):
        now = datetime.now(timezone.utc)
        token = jwt.encode(
            {
                'user_id': user.id,
                'iat': now,
                'exp': now + timedelta(hours=1),
            },
            secret_key,
            algorithm='HS256',
        )
        return jsonify({'token': token}), 200

    return jsonify({'error': 'Invalid credentials'}), 401


@api_auth.route('/api/tasks', methods=['GET'])
@token_required
def api_get_tasks(current_user_id):
    # Match web UI behavior: include legacy rows with NULL is_deleted,
    # and keep is_archived unfiltered since archiving is not implemented in UI.
    tasks = (
        Task.query.filter(
            Task.user_id == current_user_id,
            or_(Task.is_deleted.is_(False), Task.is_deleted.is_(None)),
        )
        .order_by(Task.created_at.desc())
        .all()
    )
    return jsonify([
        {'id': t.id, 'title': t.title, 'priority': t.priority}
        for t in tasks
    ]), 200