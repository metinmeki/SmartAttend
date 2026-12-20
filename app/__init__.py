import os

from flask import Flask
from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy

from config import Config

db = SQLAlchemy()
login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message_category = "warning"


def create_app(config_class=Config):
    app = Flask(__name__, instance_path=os.path.join(os.path.dirname(os.path.dirname(__file__)), "instance"))
    app.config.from_object(config_class)

    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    if not app.config["SECRET_KEY"]:
        app.config["SECRET_KEY"] = _load_secret_key(app.instance_path)

    db.init_app(app)
    login_manager.init_app(app)

    from .routes.auth import bp as auth_bp
    from .routes.main import bp as main_bp
    from .routes.students import bp as students_bp
    from .routes.courses import bp as courses_bp
    from .routes.attendance import bp as attendance_bp
    from .routes.reports import bp as reports_bp
    from .routes.users import bp as users_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(students_bp, url_prefix="/students")
    app.register_blueprint(courses_bp, url_prefix="/courses")
    app.register_blueprint(attendance_bp, url_prefix="/attendance")
    app.register_blueprint(reports_bp, url_prefix="/reports")
    app.register_blueprint(users_bp, url_prefix="/users")

    with app.app_context():
        from . import models  # noqa: F401
        db.create_all()
        _create_default_admin(app)

    from .cli import register_cli
    register_cli(app)
    _register_security(app)

    return app


def _load_secret_key(folder):
    """Random key, created once and kept in instance/ so logins survive a restart."""
    import secrets

    path = os.path.join(folder, "secret_key")
    if not os.path.exists(path):
        with open(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600), "w") as f:
            f.write(secrets.token_hex(32))
    with open(path) as f:
        return f.read().strip()


def _register_security(app):
    """Simple CSRF protection for every POST form + friendly error pages."""
    import secrets

    from flask import abort, redirect, render_template, request, session, url_for
    from flask_login import current_user

    def csrf_token():
        if "_csrf" not in session:
            session["_csrf"] = secrets.token_hex(16)
        return session["_csrf"]

    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def check_csrf():
        if request.method == "POST" and not app.config.get("TESTING_NO_CSRF"):
            token = request.form.get("_csrf")
            if not token or token != session.get("_csrf"):
                abort(400, description="Form expired. Go back, refresh the page and try again.")

    @app.before_request
    def force_password_change():
        allowed = {"static", "auth.change_password", "auth.logout", "main.manifest", "main.service_worker"}
        if session.get("must_change_password") and request.endpoint not in allowed and current_user.is_authenticated:
            return redirect(url_for("auth.change_password"))

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(413)
    def error_page(e):
        return render_template("error.html", error=e), e.code


def _create_default_admin(app):
    from .models import User

    if User.query.count() == 0:
        admin = User(
            username=app.config["DEFAULT_ADMIN_USERNAME"],
            full_name="Administrator",
            role="admin",
        )
        admin.set_password(app.config["DEFAULT_ADMIN_PASSWORD"])
        db.session.add(admin)
        db.session.commit()
