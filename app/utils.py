import os
from functools import wraps

from flask import abort, current_app
from flask_login import current_user


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in current_app.config["ALLOWED_EXTENSIONS"]


def delete_photo_files(filenames):
    """Remove classroom photos from disk, and their session folder once it is empty."""
    for name in filenames:
        path = os.path.join(current_app.config["UPLOAD_FOLDER"], name)
        if os.path.exists(path):
            os.remove(path)
        folder = os.path.dirname(path)
        if os.path.isdir(folder) and not os.listdir(folder):
            os.rmdir(folder)


def can_access_course(course):
    """Admins see every course; teachers only their own."""
    return current_user.is_admin or course.teacher_id == current_user.id


def visible_courses():
    from .models import Course

    q = Course.query.order_by(Course.code)
    if not current_user.is_admin:
        q = q.filter_by(teacher_id=current_user.id)
    return q.all()
