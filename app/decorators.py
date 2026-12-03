from functools import wraps
from flask import current_app, jsonify, request
import jwt

from app.models import User, db


def token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        auth_header = request.headers.get('Authorization')
        if not auth_header or not auth_header.strip():
            return jsonify({'error': 'Token is missing'}), 401

        parts = auth_header.strip().split()
        if len(parts) != 2 or parts[0].lower() != 'bearer' or not parts[1]:
            return jsonify({'error': 'Invalid authorization header'}), 401

        token = parts[1]

        secret_key = current_app.config.get('SECRET_KEY')
        if not secret_key:
            return jsonify({'error': 'Server configuration error'}), 500

        try:
            payload = jwt.decode(
                token,
                secret_key,
                algorithms=['HS256'],
                options={'require': ['exp', 'user_id']},
            )
        except jwt.ExpiredSignatureError:
            return jsonify({'error': 'Token expired'}), 401
        except jwt.InvalidTokenError:
            return jsonify({'error': 'Invalid token'}), 401

        user_id = payload.get('user_id')
        if isinstance(user_id, bool) or not isinstance(user_id, int):
            return jsonify({'error': 'Invalid token payload'}), 401

        # Reject tokens whose user account was deleted after issuance
        user = db.session.get(User, user_id)
        if user is None:
            return jsonify({'error': 'User not found'}), 401

        return f(user.id, *args, **kwargs)

    return decorated