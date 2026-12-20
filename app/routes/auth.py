import time

from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

from .. import db
from ..models import User

bp = Blueprint("auth", __name__)

MAX_FAILURES = 5
LOCK_SECONDS = 300
_failures = {}  # username -> times of recent wrong passwords (kept in memory)


def _recent_failures(username):
    recent = [t for t in _failures.get(username, []) if time.time() - t < LOCK_SECONDS]
    if recent:
        _failures[username] = recent
    else:
        _failures.pop(username, None)
    return recent


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if len(_recent_failures(username)) >= MAX_FAILURES:
            flash("Too many wrong passwords. Wait 5 minutes and try again.", "danger")
            return render_template("login.html"), 429
        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password):
            _failures.pop(username, None)
            if password == current_app.config["DEFAULT_ADMIN_PASSWORD"]:
                # Everyone knows this password: block the app until it is changed
                login_user(user)
                session["must_change_password"] = True
                flash("Choose a new password before you continue.", "warning")
                return redirect(url_for("auth.change_password"))
            login_user(user, remember=bool(request.form.get("remember")))
            nxt = request.args.get("next")
            if nxt and nxt.startswith("/") and not nxt.startswith("//"):
                return redirect(nxt)
            return redirect(url_for("main.dashboard"))
        if user:
            _failures.setdefault(username, []).append(time.time())
        flash("Wrong username or password.", "danger")
    return render_template("login.html")


@bp.route("/logout")
@login_required
def logout():
    logout_user()
    session.pop("must_change_password", None)
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))


@bp.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        if not current_user.check_password(request.form.get("current", "")):
            flash("Current password is wrong.", "danger")
        elif len(request.form.get("new", "")) < 6:
            flash("New password must be at least 6 characters.", "danger")
        elif request.form["new"] == current_app.config["DEFAULT_ADMIN_PASSWORD"]:
            flash("Choose a password other than the default one.", "danger")
        elif request.form.get("new") != request.form.get("confirm"):
            flash("Passwords do not match.", "danger")
        else:
            current_user.set_password(request.form["new"])
            db.session.commit()
            session.pop("must_change_password", None)
            # A new password ends all old logins; keep this device logged in
            login_user(current_user._get_current_object(), remember="remember_token" in request.cookies)
            flash("Password changed.", "success")
            return redirect(url_for("main.dashboard"))
    return render_template("change_password.html")
