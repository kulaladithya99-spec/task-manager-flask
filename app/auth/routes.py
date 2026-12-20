from urllib.parse import urlparse

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import func
from werkzeug.security import check_password_hash, generate_password_hash

from app.models import Task, User, db

auth = Blueprint('auth', __name__)


def _is_safe_redirect(target):
    if not target:
        return False
    parsed = urlparse(target)
    return not parsed.scheme and not parsed.netloc and target.startswith('/') and not target.startswith('//')


@auth.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard.home'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email    = request.form.get('email',    '').strip().lower()
        password = request.form.get('password', '')
        confirm  = request.form.get('confirm',  '')

        # Validation
        if not username or not email or not password:
            flash('All fields are required.', 'error')
            return render_template('auth/register.html')

        if len(username) > 80:
            flash('Username must be 80 characters or fewer.', 'error')
            return render_template('auth/register.html')

        if len(email) > 120:
            flash('Email must be 120 characters or fewer.', 'error')
            return render_template('auth/register.html')

        if len(password) < 6:
            flash('Password must be at least 6 characters.', 'error')
            return render_template('auth/register.html')

        if password != confirm:
            flash('Passwords do not match.', 'error')
            return render_template('auth/register.html')

        if User.query.filter(func.lower(User.email) == email).first():
            flash('Email already registered.', 'error')
            return render_template('auth/register.html')

        if User.query.filter_by(username=username).first():
            flash('Username already taken.', 'error')
            return render_template('auth/register.html')

        # Create user — hash the password
        hashed = generate_password_hash(password)
        user   = User(username=username, email=email, password=hashed)
        db.session.add(user)
        db.session.commit()

        flash('Account created! Please login.', 'success')
        return redirect(url_for('auth.login'))

    return render_template('auth/register.html')


@auth.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard.home'))

    if request.method == 'POST':
        email    = request.form.get('email',    '').strip().lower()
        password = request.form.get('password', '')

        user = User.query.filter(func.lower(User.email) == email).first()

        # Check user exists and password is correct
        if not user or not check_password_hash(user.password, password):
            flash('Invalid email or password.', 'error')
            return render_template('auth/login.html')

        login_user(user)
        flash(f'Welcome back, {user.username}!', 'success')
        next_page = request.args.get('next')
        if _is_safe_redirect(next_page):
            return redirect(next_page)
        return redirect(url_for('dashboard.home'))

    return render_template('auth/login.html')


@auth.route('/logout', methods=['POST'])
@login_required
def logout():
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('auth.login'))


# ── Profile page ────────────────────────────────────────────
@auth.route('/profile')
@login_required
def profile():
    active_query = Task.query.filter(
        Task.user_id == current_user.id,
        Task.active_filter(),
    )
    total   = active_query.count()
    done    = active_query.filter(Task.done.is_(True)).count()
    pending = active_query.filter(Task.done.is_(False)).count()
    return render_template('auth/profile.html',
                           total=total, done=done, pending=pending)


# ── Account settings ────────────────────────────────────────
@auth.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    if request.method == 'POST':
        action = request.form.get('action')

        # Change username
        if action == 'username':
            new_username = request.form.get('username', '').strip()
            if not new_username:
                flash('Username cannot be empty.', 'error')
            elif len(new_username) > 80:
                flash('Username must be 80 characters or fewer.', 'error')
            elif new_username == current_user.username:
                flash('No changes made to username.', 'info')
            elif User.query.filter(
                User.username == new_username,
                User.id != current_user.id,
            ).first():
                flash('Username already taken.', 'error')
            else:
                current_user.username = new_username
                db.session.commit()
                flash('Username updated!', 'success')

        # Change password
        elif action == 'password':
            current_pw = request.form.get('current_password', '')
            new_pw     = request.form.get('new_password',     '')
            confirm_pw = request.form.get('confirm_password', '')

            if not check_password_hash(current_user.password, current_pw):
                flash('Current password is incorrect.', 'error')
            elif len(new_pw) < 6:
                flash('New password must be at least 6 characters.', 'error')
            elif new_pw != confirm_pw:
                flash('New passwords do not match.', 'error')
            else:
                current_user.password = generate_password_hash(new_pw)
                db.session.commit()
                flash('Password updated!', 'success')

        return redirect(url_for('auth.settings'))

    return render_template('auth/settings.html')