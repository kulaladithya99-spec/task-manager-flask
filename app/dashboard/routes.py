from datetime import datetime
from flask import Blueprint, render_template
from flask_login import current_user
from sqlalchemy import and_, func

from app.models import Category, Task, db

dashboard = Blueprint('dashboard', __name__)


@dashboard.route('/')
def home():
    if not current_user.is_authenticated:
        return render_template('welcome.html')

    active_query = Task.query.filter(
        Task.user_id == current_user.id,
        Task.active_filter(),
    )

    # Task counts
    total   = active_query.count()
    done    = active_query.filter(Task.done.is_(True)).count()
    pending = active_query.filter(Task.done.is_(False)).count()

    # Overdue — pending tasks where due_date has passed
    today   = datetime.utcnow().date()
    overdue = active_query.filter(
        Task.done.is_(False),
        Task.due_date < today,
    ).count()

    # Progress percentage
    percent = round((done / total * 100)) if total > 0 else 0

    # Recent 5 active tasks
    recent = active_query.order_by(Task.created_at.desc()).limit(5).all()

    # Categories with active (non-deleted) task counts in a single query
    category_rows = (
        db.session.query(Category, func.count(Task.id))
        .outerjoin(
            Task,
            and_(Task.category_id == Category.id, Task.active_filter()),
        )
        .filter(Category.user_id == current_user.id)
        .group_by(Category.id)
        .order_by(Category.name.asc())
        .all()
    )

    return render_template('dashboard/index.html',
                           total=total,
                           done=done,
                           pending=pending,
                           overdue=overdue,
                           percent=percent,
                           recent=recent,
                           category_rows=category_rows)