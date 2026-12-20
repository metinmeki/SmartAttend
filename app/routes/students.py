import csv
import io

from flask import Blueprint, Response, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from .. import db
from ..face_engine import FaceEngine, ModelsMissingError, get_engine
from ..models import Course, FaceEmbedding, Student
from ..utils import admin_required, allowed_file, can_access_course, delete_photo_files

bp = Blueprint("students", __name__)


@bp.route("/")
@login_required
@admin_required
def list_students():
    q = request.args.get("q", "").strip()
    query = Student.query
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Student.full_name.ilike(like), Student.student_code.ilike(like)))
    students = query.order_by(Student.full_name).all()
    return render_template("students/list.html", students=students, q=q)


@bp.route("/new", methods=["GET", "POST"])
@login_required
@admin_required
def new_student():
    courses = Course.query.order_by(Course.code).all()
    if request.method == "POST":
        code = request.form.get("student_code", "").strip()
        name = request.form.get("full_name", "").strip()
        if not code or not name:
            flash("Student ID and name are required.", "danger")
        elif Student.query.filter_by(student_code=code).first():
            flash("A student with this ID already exists.", "danger")
        else:
            s = Student(
                student_code=code,
                full_name=name,
                email=request.form.get("email", "").strip() or None,
                consent=bool(request.form.get("consent")),
            )
            ids = [int(i) for i in request.form.getlist("courses")]
            s.courses = Course.query.filter(Course.id.in_(ids)).all() if ids else []
            db.session.add(s)
            db.session.commit()
            flash("Student added. Now register their face.", "success")
            return redirect(url_for("students.enroll", student_id=s.id))
    return render_template("students/form.html", student=None, courses=courses)


@bp.route("/<int:student_id>/edit", methods=["GET", "POST"])
@login_required
@admin_required
def edit_student(student_id):
    s = db.get_or_404(Student, student_id)
    courses = Course.query.order_by(Course.code).all()
    if request.method == "POST":
        code = request.form.get("student_code", "").strip()
        other = Student.query.filter(Student.student_code == code, Student.id != s.id).first()
        if not code or not request.form.get("full_name", "").strip():
            flash("Student ID and name are required.", "danger")
        elif other:
            flash("Another student already has this ID.", "danger")
        else:
            s.student_code = code
            s.full_name = request.form["full_name"].strip()
            s.email = request.form.get("email", "").strip() or None
            s.consent = bool(request.form.get("consent"))
            if not s.consent and s.faces:
                s.faces = []  # consent withdrawn: delete the stored face signatures
                flash("Consent withdrawn. The student's face data was deleted.", "info")
            ids = [int(i) for i in request.form.getlist("courses")]
            s.courses = Course.query.filter(Course.id.in_(ids)).all() if ids else []
            db.session.commit()
            flash("Student updated.", "success")
            return redirect(url_for("students.view_student", student_id=s.id))
    return render_template("students/form.html", student=s, courses=courses)


@bp.route("/<int:student_id>")
@login_required
def view_student(student_id):
    s = db.get_or_404(Student, student_id)
    # Teachers see only their own students, and only their own courses
    courses = [c for c in s.courses if can_access_course(c)]
    if not courses and not current_user.is_admin:
        abort(403)
    per_course = []
    for c in courses:
        recs = [r for r in s.records if r.session.course_id == c.id and r.session.confirmed]
        present = sum(1 for r in recs if r.status == "present")
        per_course.append({"course": c, "total": len(recs), "present": present,
                           "percent": round(100 * present / len(recs), 1) if recs else None})
    return render_template("students/view.html", student=s, per_course=per_course)


def _photos_naming(student):
    """Classroom photos that have this student's name drawn on them."""
    photos = set(student.photos)
    # Photos taken before names were tracked: use the sessions where the face was recognised
    threshold = current_app.config["MATCH_THRESHOLD"]
    for r in student.records:
        if r.similarity is not None and r.similarity >= threshold:
            photos.update(p for p in r.session.photos if not p.students)
    return photos


@bp.route("/<int:student_id>/delete", methods=["POST"])
@login_required
@admin_required
def delete_student(student_id):
    s = db.get_or_404(Student, student_id)
    photos = _photos_naming(s)
    files = [p.filename for p in photos]
    for p in photos:
        db.session.delete(p)
    db.session.delete(s)
    db.session.commit()
    delete_photo_files(files)
    flash("Student deleted together with face data, attendance records and the photos showing their name.", "info")
    return redirect(url_for("students.list_students"))


@bp.route("/<int:student_id>/enroll", methods=["GET", "POST"])
@login_required
@admin_required
def enroll(student_id):
    s = db.get_or_404(Student, student_id)
    if request.method == "POST":
        if not s.consent:
            flash("The student must give consent before face registration (edit the student).", "danger")
            return redirect(url_for("students.enroll", student_id=s.id))
        files = [f for f in request.files.getlist("photos") if f and f.filename]
        if not files:
            flash("Choose or capture at least one photo.", "warning")
            return redirect(url_for("students.enroll", student_id=s.id))
        try:
            engine = get_engine()
        except ModelsMissingError as e:
            flash(str(e), "danger")
            return redirect(url_for("students.enroll", student_id=s.id))

        added, errors = 0, []
        for f in files:
            if not allowed_file(f.filename):
                errors.append(f"{f.filename}: unsupported file type")
                continue
            img = FaceEngine.read_image(f.read())
            if img is None:
                errors.append(f"{f.filename}: could not read image")
                continue
            emb, info = engine.enroll_embedding(img)
            if emb is None:
                errors.append(f"{f.filename}: {info}")
                continue
            db.session.add(FaceEmbedding(student=s, vector=FaceEmbedding.from_array(emb), quality=info))
            added += 1
        db.session.commit()
        if added:
            flash(f"{added} face sample(s) registered for {s.full_name}.", "success")
        for e in errors:
            flash(e, "warning")
        return redirect(url_for("students.enroll", student_id=s.id))
    return render_template("students/enroll.html", student=s)


@bp.route("/<int:student_id>/faces/clear", methods=["POST"])
@login_required
@admin_required
def clear_faces(student_id):
    s = db.get_or_404(Student, student_id)
    FaceEmbedding.query.filter_by(student_id=s.id).delete()
    db.session.commit()
    flash("All face samples removed for this student.", "info")
    return redirect(url_for("students.enroll", student_id=s.id))


@bp.route("/import", methods=["GET", "POST"])
@login_required
@admin_required
def import_students():
    if request.method == "POST":
        f = request.files.get("csv_file")
        if not f or not f.filename.lower().endswith(".csv"):
            flash("Upload a .csv file.", "danger")
            return redirect(url_for("students.import_students"))

        try:
            text = f.read().decode("utf-8-sig")  # strip BOM if present
        except UnicodeDecodeError:
            flash("Could not read the file — save it as UTF-8 CSV.", "danger")
            return redirect(url_for("students.import_students"))

        reader = csv.DictReader(io.StringIO(text))
        required_cols = {"student_code", "full_name"}
        if not required_cols.issubset(set(reader.fieldnames or [])):
            flash("CSV must have columns: student_code, full_name (plus optional email, consent, courses).", "danger")
            return redirect(url_for("students.import_students"))

        added = skipped = 0
        errors = []
        for i, row in enumerate(reader, 2):
            code = (row.get("student_code") or "").strip()
            name = (row.get("full_name") or "").strip()
            if not code or not name:
                errors.append(f"Row {i}: student_code and full_name are required — skipped.")
                continue
            if Student.query.filter_by(student_code=code).first():
                skipped += 1
                continue

            consent_val = (row.get("consent") or "").strip().lower()
            s = Student(
                student_code=code,
                full_name=name,
                email=(row.get("email") or "").strip() or None,
                consent=consent_val in ("yes", "true", "1", "y"),
            )
            course_codes = [c.strip() for c in (row.get("courses") or "").split(";") if c.strip()]
            if course_codes:
                s.courses = Course.query.filter(Course.code.in_(course_codes)).all()
            db.session.add(s)
            added += 1

        db.session.commit()
        if added:
            flash(f"Imported {added} student(s). {skipped} skipped (already exist).", "success")
        else:
            flash(f"No new students added. {skipped} already existed.", "info")
        for e in errors[:5]:
            flash(e, "warning")
        return redirect(url_for("students.list_students"))

    return render_template("students/import.html")


@bp.route("/import/template")
@login_required
@admin_required
def import_template_students():
    content = (
        "student_code,full_name,email,consent,courses\n"
        "S001,Ahmed Ali,ahmed@example.com,yes,CS301;CS302\n"
        "S002,Sara Hassan,,yes,CS301\n"
        "S003,Omar Hasan,,,\n"
    )
    return Response(
        content,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=students_template.csv"},
    )


@bp.route("/<int:student_id>/check-face", methods=["POST"])
@login_required
@admin_required
def check_face(student_id):
    """AJAX: returns whether the uploaded image contains a usable face."""
    f = request.files.get("photo")
    if not f:
        return {"ok": False, "msg": "No photo received"}, 400
    img = FaceEngine.read_image(f.read())
    if img is None:
        return {"ok": False, "msg": "Cannot decode image"}, 400
    try:
        engine = get_engine()
    except ModelsMissingError as e:
        return {"ok": False, "msg": str(e)}, 503
    emb, info = engine.enroll_embedding(img)
    if emb is None:
        return {"ok": False, "msg": info}
    return {"ok": True, "quality": float(info)}
