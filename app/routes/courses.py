from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import login_required

from .. import db
from ..models import Course, Student, User
from ..utils import admin_required, can_access_course, delete_photo_files, visible_courses

bp = Blueprint("courses", __name__)


@bp.route("/")
@login_required
def list_courses():
    return render_template("courses/list.html", courses=visible_courses())


def _save_course(course=None):
    code = request.form.get("code", "").strip()
    name = request.form.get("name", "").strip()
    teacher_id = request.form.get("teacher_id", type=int)
    if not code or not name:
        flash("Course code and name are required.", "danger")
        return None
    q = Course.query.filter(Course.code == code)
    if course:
        q = q.filter(Course.id != course.id)
    if q.first():
        flash("A course with this code already exists.", "danger")
        return None
    course = course or Course()
    course.code, course.name, course.teacher_id = code, name, teacher_id
    db.session.add(course)
    db.session.commit()
    return course


@bp.route("/new", methods=["GET", "POST"])
@login_required
@admin_required
def new_course():
    if request.method == "POST":
        c = _save_course()
        if c:
            flash("Course created. Now add students to it.", "success")
            return redirect(url_for("courses.view_course", course_id=c.id))
    teachers = User.query.order_by(User.full_name).all()
    return render_template("courses/form.html", course=None, teachers=teachers)


@bp.route("/<int:course_id>/edit", methods=["GET", "POST"])
@login_required
@admin_required
def edit_course(course_id):
    c = db.get_or_404(Course, course_id)
    if request.method == "POST":
        if _save_course(c):
            flash("Course updated.", "success")
            return redirect(url_for("courses.view_course", course_id=c.id))
    teachers = User.query.order_by(User.full_name).all()
    return render_template("courses/form.html", course=c, teachers=teachers)


@bp.route("/<int:course_id>")
@login_required
def view_course(course_id):
    c = db.get_or_404(Course, course_id)
    if not can_access_course(c):
        abort(403)
    not_enrolled = (
        Student.query.filter(~Student.courses.any(Course.id == c.id)).order_by(Student.full_name).all()
    )
    return render_template("courses/view.html", course=c, not_enrolled=not_enrolled)


@bp.route("/<int:course_id>/students", methods=["POST"])
@login_required
@admin_required
def update_students(course_id):
    c = db.get_or_404(Course, course_id)
    action = request.form.get("action")
    ids = [int(i) for i in request.form.getlist("student_ids")]
    students = Student.query.filter(Student.id.in_(ids)).all() if ids else []
    if action == "add":
        for s in students:
            if s not in c.students:
                c.students.append(s)
        flash(f"{len(students)} student(s) added to the course.", "success")
    elif action == "remove":
        for s in students:
            if s in c.students:
                c.students.remove(s)
        flash(f"{len(students)} student(s) removed from the course.", "info")
    db.session.commit()
    return redirect(url_for("courses.view_course", course_id=c.id))


@bp.route("/<int:course_id>/delete", methods=["POST"])
@login_required
@admin_required
def delete_course(course_id):
    c = db.get_or_404(Course, course_id)
    files = [p.filename for sess in c.sessions for p in sess.photos]
    db.session.delete(c)
    db.session.commit()
    delete_photo_files(files)
    flash("Course deleted.", "info")
    return redirect(url_for("courses.list_courses"))
