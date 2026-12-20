from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func

from app.form import TaskForm
from app.models import Category, Task, db

tasks = Blueprint('tasks', __name__)


def _escape_like(value):
    return value.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')


@tasks.route('/')
@login_required
def index():
    status      = request.args.get('status',      'all')
    priority    = request.args.get('priority',    'all')
    category_id = request.args.get('category_id', 'all')
    search      = request.args.get('search',      '').strip()
    page        = request.args.get('page', 1, type=int) or 1
    if page < 1:
        page = 1

    query = Task.query.filter(
        Task.user_id == current_user.id,
        Task.active_filter(),
    )

    if status == 'done':
        query = query.filter_by(done=True)
    elif status == 'pending':
        query = query.filter_by(done=False)

    if priority != 'all':
        query = query.filter_by(priority=priority)

    if category_id != 'all':
        try:
            parsed_cat_id = int(category_id)
            query = query.filter_by(category_id=parsed_cat_id)
            category_id = str(parsed_cat_id)
        except ValueError:
            category_id = 'all'

    if search:
        escaped = _escape_like(search)
        query = query.filter(Task.title.ilike(f'%{escaped}%', escape='\\'))

    ordered_query = query.order_by(Task.created_at.desc())
    pagination = ordered_query.paginate(page=page, per_page=5, error_out=False)
    if pagination.pages and page > pagination.pages:
        pagination = ordered_query.paginate(page=pagination.pages, per_page=5, error_out=False)

    categories = Category.query.filter_by(user_id=current_user.id).order_by(Category.name.asc()).all()

    return render_template('tasks/index.html',
                           tasks=pagination.items,
                           pagination=pagination,
                           categories=categories,
                           status=status,
                           priority=priority,
                           category_id=category_id,
                           search=search)


# ── Add task ────────────────────────────────────────────────


@tasks.route('/add', methods=['GET', 'POST'])
@login_required
def add():
    categories = Category.query.filter_by(user_id=current_user.id).order_by(Category.name.asc()).all()

    form = TaskForm()
    # Populate category choices dynamically — (0, 'No Category') as a fallback option
    form.category_id.choices = [(0, 'No Category')] + [(c.id, c.name) for c in categories]

    if form.validate_on_submit():
        description = form.description.data.strip() if form.description.data else None
        task = Task(
            title       = form.title.data.strip(),
            description = description or None,
            priority    = form.priority.data,
            due_date    = form.due_date.data,
            category_id = form.category_id.data if form.category_id.data != 0 else None,
            user_id     = current_user.id
        )
        db.session.add(task)
        db.session.commit()

        flash('Task added successfully!', 'success')
        return redirect(url_for('tasks.index'))

    return render_template('tasks/add.html', form=form)


# ── Edit task ───────────────────────────────────────────────
@tasks.route('/edit/<int:task_id>', methods=['GET', 'POST'])
@login_required
def edit(task_id):
    task = Task.query.filter_by(id=task_id, user_id=current_user.id).first_or_404()
    categories = Category.query.filter_by(user_id=current_user.id).order_by(Category.name.asc()).all()

    form = TaskForm(obj=task)
    form.category_id.choices = [(0, 'No Category')] + [(c.id, c.name) for c in categories]
    if request.method == 'GET' and task.category_id is None:
        form.category_id.data = 0

    if form.validate_on_submit():
        description = form.description.data.strip() if form.description.data else None
        task.title       = form.title.data.strip()
        task.description = description or None
        task.priority    = form.priority.data
        task.due_date    = form.due_date.data
        task.category_id = form.category_id.data if form.category_id.data != 0 else None
        db.session.commit()

        flash('Task updated!', 'success')
        return redirect(url_for('tasks.index'))

    return render_template('tasks/edit.html', task=task, form=form)


# ── Toggle complete ─────────────────────────────────────────
@tasks.route('/complete/<int:task_id>', methods=['POST'])
@login_required
def complete(task_id):
    task = Task.query.filter_by(id=task_id, user_id=current_user.id).first_or_404()
    task.done = not task.done
    db.session.commit()
    return redirect(url_for('tasks.index'))


# ── Delete task ─────────────────────────────────────────────
@tasks.route('/delete/<int:task_id>', methods=['POST'])
@login_required
def delete(task_id):
    task = Task.query.filter_by(id=task_id, user_id=current_user.id).first_or_404()
    was_hidden = bool(task.is_deleted)
    db.session.delete(task)
    db.session.commit()
    flash('Task deleted.', 'info')
    if was_hidden:
        return redirect(url_for('tasks.hidden'))
    return redirect(url_for('tasks.index'))


# ── Hide / Unhide task ──────────────────────────────────────
@tasks.route('/toggle_hide/<int:task_id>', methods=['POST'])
@login_required
def toggle_hide(task_id):
    task = Task.query.filter_by(id=task_id, user_id=current_user.id).first_or_404()
    task.is_deleted = not bool(task.is_deleted)
    db.session.commit()

    if task.is_deleted:
        flash('Task hidden.', 'info')
        return redirect(url_for('tasks.index'))
    flash('Task restored.', 'success')
    return redirect(url_for('tasks.hidden'))


@tasks.route('/hidden')
@login_required
def hidden():
    hidden_tasks = Task.query.filter_by(
        user_id=current_user.id, is_deleted=True
    ).order_by(Task.created_at.desc()).all()

    return render_template('tasks/hidden.html', tasks=hidden_tasks)


# ── Add category ────────────────────────────────────────────
@tasks.route('/category/add', methods=['POST'])
@login_required
def add_category():
    name = request.form.get('name', '').strip()
    if not name:
        flash('Category name is required.', 'error')
        return redirect(url_for('tasks.index'))

    if len(name) > 50:
        flash('Category name must be 50 characters or fewer.', 'error')
        return redirect(url_for('tasks.index'))

    # Case-insensitive duplicate check per user
    existing = Category.query.filter(
        Category.user_id == current_user.id,
        func.lower(Category.name) == name.lower(),
    ).first()

    if existing:
        flash('Category already exists.', 'error')
        return redirect(url_for('tasks.index'))

    category = Category(name=name, user_id=current_user.id)
    db.session.add(category)
    db.session.commit()
    flash(f'Category "{name}" created!', 'success')
    return redirect(url_for('tasks.index'))


# ── Delete category ─────────────────────────────────────────
@tasks.route('/category/delete/<int:cat_id>', methods=['POST'])
@login_required
def delete_category(cat_id):
    category = Category.query.filter_by(
        id=cat_id, user_id=current_user.id
    ).first_or_404()

    # Tasks in this category become uncategorized — not deleted
    for task in category.tasks:
        task.category_id = None

    db.session.delete(category)
    db.session.commit()
    flash(f'Category "{category.name}" deleted.', 'info')
    return redirect(url_for('tasks.index'))