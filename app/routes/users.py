import csv
import io

from flask import Blueprint, Response, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user

from .. import db
from ..models import ClassSession, User
from ..utils import admin_required

bp = Blueprint("users", __name__)


@bp.route("/")
@login_required
@admin_required
def list_users():
    return render_template("users/list.html", users=User.query.order_by(User.role, User.full_name).all())


@bp.route("/new", methods=["GET", "POST"])
@login_required
@admin_required
def new_user():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if not username or not request.form.get("full_name", "").strip():
            flash("Username and full name are required.", "danger")
        elif len(password) < 6:
            flash("Password must be at least 6 characters.", "danger")
        elif User.query.filter_by(username=username).first():
            flash("Username already taken.", "danger")
        else:
            u = User(username=username, full_name=request.form["full_name"].strip(),
                     role="admin" if request.form.get("role") == "admin" else "teacher")
            u.set_password(password)
            db.session.add(u)
            db.session.commit()
            flash(f"User '{username}' created.", "success")
            return redirect(url_for("users.list_users"))
    return render_template("users/form.html", user=None)


@bp.route("/<int:user_id>/edit", methods=["GET", "POST"])
@login_required
@admin_required
def edit_user(user_id):
    u = db.get_or_404(User, user_id)
    if request.method == "POST":
        u.full_name = request.form.get("full_name", u.full_name).strip() or u.full_name
        if u.id != current_user.id:  # don't let an admin demote themselves
            u.role = "admin" if request.form.get("role") == "admin" else "teacher"
        if request.form.get("password"):
            if len(request.form["password"]) < 6:
                flash("Password must be at least 6 characters.", "danger")
                return render_template("users/form.html", user=u)
            u.set_password(request.form["password"])
        db.session.commit()
        if u.id == current_user.id:
            login_user(u)  # a new password ends old logins; keep this one
        flash("User updated.", "success")
        return redirect(url_for("users.list_users"))
    return render_template("users/form.html", user=u)


@bp.route("/import", methods=["GET", "POST"])
@login_required
@admin_required
def import_users():
    if request.method == "POST":
        f = request.files.get("csv_file")
        if not f or not f.filename.lower().endswith(".csv"):
            flash("Upload a .csv file.", "danger")
            return redirect(url_for("users.import_users"))

        try:
            text = f.read().decode("utf-8-sig")
        except UnicodeDecodeError:
            flash("Could not read the file — save it as UTF-8 CSV.", "danger")
            return redirect(url_for("users.import_users"))

        reader = csv.DictReader(io.StringIO(text))
        required_cols = {"username", "full_name", "password"}
        if not required_cols.issubset(set(reader.fieldnames or [])):
            flash("CSV must have columns: username, full_name, password (plus optional role).", "danger")
            return redirect(url_for("users.import_users"))

        added = skipped = 0
        errors = []
        for i, row in enumerate(reader, 2):
            username = (row.get("username") or "").strip()
            name = (row.get("full_name") or "").strip()
            password = (row.get("password") or "").strip()
            if not username or not name or not password:
                errors.append(f"Row {i}: username, full_name and password are required — skipped.")
                continue
            if len(password) < 6:
                errors.append(f"Row {i} ({username}): password must be at least 6 characters — skipped.")
                continue
            if User.query.filter_by(username=username).first():
                skipped += 1
                continue

            role_val = (row.get("role") or "teacher").strip().lower()
            u = User(
                username=username,
                full_name=name,
                role="admin" if role_val == "admin" else "teacher",
            )
            u.set_password(password)
            db.session.add(u)
            added += 1

        db.session.commit()
        if added:
            flash(f"Imported {added} user(s). {skipped} skipped (username already exists).", "success")
        else:
            flash(f"No new users added. {skipped} already existed.", "info")
        for e in errors[:5]:
            flash(e, "warning")
        return redirect(url_for("users.list_users"))

    return render_template("users/import.html")


@bp.route("/import/template")
@login_required
@admin_required
def import_template_users():
    content = (
        "username,full_name,role,password\n"
        "teacher1,Dr. Ali Ahmed,teacher,temp1234\n"
        "teacher2,Ms. Sara Hassan,teacher,temp1234\n"
        "admin2,Department Admin,admin,temp1234\n"
    )
    return Response(
        content,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=staff_template.csv"},
    )


@bp.route("/<int:user_id>/delete", methods=["POST"])
@login_required
@admin_required
def delete_user(user_id):
    u = db.get_or_404(User, user_id)
    if u.id == current_user.id:
        flash("You cannot delete your own account.", "danger")
    else:
        for c in u.courses:
            c.teacher_id = None
        ClassSession.query.filter_by(created_by_id=u.id).update({"created_by_id": None})
        db.session.delete(u)
        db.session.commit()
        flash("User deleted.", "info")
    return redirect(url_for("users.list_users"))
