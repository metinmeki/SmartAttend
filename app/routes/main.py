import os

from flask import Blueprint, abort, current_app, redirect, render_template, send_from_directory, url_for
from flask_login import current_user, login_required

from ..models import ClassSession, Course, FaceEmbedding, Student, SessionPhoto
from ..utils import can_access_course, visible_courses

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    return redirect(url_for("main.dashboard"))


@bp.route("/manifest.webmanifest")
def manifest():
    return send_from_directory(current_app.static_folder, "manifest.webmanifest", mimetype="application/manifest+json")


@bp.route("/sw.js")
def service_worker():
    # Served from the root (not /static) so it can control the whole site
    resp = send_from_directory(current_app.static_folder, "js/sw.js", mimetype="text/javascript")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@bp.route("/dashboard")
@login_required
def dashboard():
    courses = visible_courses()
    course_ids = [c.id for c in courses]
    recent = []
    if course_ids:
        recent = (
            ClassSession.query.filter(ClassSession.course_id.in_(course_ids))
            .order_by(ClassSession.created_at.desc())
            .limit(8)
            .all()
        )
    stats = {
        "students": Student.query.count(),
        "enrolled_faces": Student.query.join(FaceEmbedding).distinct().count(),
        "courses": len(courses),
        "sessions": ClassSession.query.filter(ClassSession.course_id.in_(course_ids)).count() if course_ids else 0,
    }
    models_ok = all(
        os.path.exists(p) and os.path.getsize(p) > 100_000
        for p in (current_app.config["DETECTOR_MODEL"], current_app.config["RECOGNIZER_MODEL"])
    )
    return render_template("dashboard.html", courses=courses, recent=recent, stats=stats, models_ok=models_ok)


@bp.route("/uploads/<path:filename>")
@login_required
def uploaded_file(filename):
    # Only allow viewing photos from sessions of courses the user can access
    photo = SessionPhoto.query.filter_by(filename=filename).first_or_404()
    if not can_access_course(photo.session.course):
        abort(403)
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], filename)
