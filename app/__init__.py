from flask import Flask, render_template
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect
from dotenv import load_dotenv
from .models import db, User, migrate
import os

load_dotenv()

login_manager = LoginManager()
csrf = CSRFProtect()


def create_app(test_config=None):
    app = Flask(__name__)

    app.config['SECRET_KEY']                  = os.getenv('SECRET_KEY')
    app.config['SQLALCHEMY_DATABASE_URI']     = os.getenv('DATABASE_URL') or 'sqlite:///taskmanager.db'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

    if test_config:
        app.config.update(test_config)

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)
    login_manager.login_view    = 'auth.login'
    login_manager.login_message = 'Please log in to access this page.'

    @login_manager.user_loader
    def load_user(user_id):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    from .auth.routes      import auth
    from .tasks.routes     import tasks
    from .dashboard.routes import dashboard
    from app.api_auth      import api_auth

    app.register_blueprint(auth,      url_prefix='/auth')
    app.register_blueprint(tasks,     url_prefix='/tasks')
    app.register_blueprint(dashboard)
    app.register_blueprint(api_auth)
    # Stateless JSON/JWT API endpoints do not use cookie sessions for auth
    csrf.exempt(api_auth)

    @app.route('/welcome')
    def welcome():
        return render_template('welcome.html')

    # 404 error handler
    @app.errorhandler(404)
    def page_not_found(e):
        return render_template('404.html'), 404

    return app