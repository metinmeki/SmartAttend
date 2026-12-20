import os
import time
import uuid
from datetime import date, datetime

import cv2
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from .. import db
from ..face_engine import FaceEngine, ModelsMissingError, draw_results, get_engine, match_faces
from ..models import Attendance, ClassSession, Course, SessionPhoto
from ..utils import allowed_file, can_access_course, delete_photo_files, visible_courses

bp = Blueprint("attendance", __name__)


def _get_session(session_id):
    sess = db.get_or_404(ClassSession, session_id)
    if not can_access_course(sess.course):
        abort(403)
    return sess


@bp.route("/take", methods=["GET", "POST"])
@login_required
def take():
    courses = visible_courses()
    if request.method == "POST":
        # Accept one or multiple course IDs (checkbox list)
        course_ids = request.form.getlist("course_id", type=int)
        selected_courses = []
        for cid in course_ids:
            c = db.session.get(Course, cid)
            if c and can_access_course(c):
                selected_courses.append(c)

        if not selected_courses:
            flash("Select at least one course.", "danger")
            return redirect(url_for("attendance.take"))
        for c in selected_courses:
            if not c.students:
                flash(f"{c.code} has no enrolled students yet.", "warning")
                return redirect(url_for("courses.view_course", course_id=c.id))

        files = [f for f in request.files.getlist("photos") if f and f.filename]
        manual = request.form.get("mode") == "manual"
        if not files and not manual:
            flash("Upload or capture at least one classroom photo.", "warning")
            return redirect(url_for("attendance.take"))

        try:
            session_date = datetime.strptime(request.form.get("date", ""), "%Y-%m-%d").date()
        except ValueError:
            session_date = date.today()
        title = request.form.get("title", "").strip() or None

        # ── Detect faces ONCE across all photos (the expensive step) ──────────
        photo_results = []   # list of (img_array, faces_array, embeddings_list)
        proc_time = 0.0
        if not manual:
            try:
                engine = get_engine()
            except ModelsMissingError as e:
                flash(str(e), "danger")
                return redirect(url_for("attendance.take"))

            started = time.perf_counter()
            for f in files:
                if not allowed_file(f.filename):
                    flash(f"{f.filename}: unsupported file type, skipped.", "warning")
                    continue
                img = FaceEngine.read_image(f.read())
                if img is None:
                    flash(f"{f.filename}: could not read image, skipped.", "warning")
                    continue
                img, faces, embeddings = engine.analyse_class_photo(img)
                photo_results.append((img, faces, embeddings))
            proc_time = round(time.perf_counter() - started, 2)

            if not photo_results:
                flash("None of the photos could be read, so no attendance was taken. Try again.", "danger")
                return redirect(url_for("attendance.take"))

        # ── Create one session + attendance records per course ─────────────────
        threshold = current_app.config["MATCH_THRESHOLD"]
        session_ids = []

        for course in selected_courses:
            sess = ClassSession(
                course=course,
                date=session_date,
                title=title,
                created_by_id=current_user.id,
            )
            db.session.add(sess)
            db.session.flush()

            matched = {}      # student_id -> best accepted score
            best_scores = {}  # student_id -> best similarity seen

            if not manual and photo_results:
                names = {s.id: s.full_name for s in course.students}
                folder = os.path.join(current_app.config["UPLOAD_FOLDER"], "sessions", str(sess.id))
                os.makedirs(folder, exist_ok=True)
                total_faces = unknown = 0

                for img, faces, embeddings in photo_results:
                    matches, scores = match_faces(embeddings, course.students, threshold)
                    total_faces += len(faces)
                    unknown += len(faces) - len(matches)
                    for sid, sc in scores.items():
                        best_scores[sid] = max(best_scores.get(sid, -1), sc)
                    for sid, sc in matches.values():
                        matched[sid] = max(matched.get(sid, 0), sc)

                    annotated = draw_results(img, faces, matches, names)
                    fname = f"{uuid.uuid4().hex}.jpg"
                    cv2.imwrite(os.path.join(folder, fname), annotated, [cv2.IMWRITE_JPEG_QUALITY, 85])
                    named = {sid for sid, _ in matches.values()}
                    db.session.add(SessionPhoto(
                        session=sess,
                        filename=f"sessions/{sess.id}/{fname}",
                        students=[s for s in course.students if s.id in named],
                    ))

                sess.faces_detected = total_faces
                sess.unknown_faces = unknown
                sess.processing_seconds = proc_time

            for s in course.students:
                db.session.add(Attendance(
                    session=sess,
                    student_id=s.id,
                    status="present" if s.id in matched else "absent",
                    similarity=matched.get(s.id, best_scores.get(s.id)),
                    method="manual" if manual else "auto",
                ))
            session_ids.append(sess.id)

        db.session.commit()

        n = len(selected_courses)
        if not manual:
            flash(
                f"Processed {n} course(s) in {proc_time}s. Review and confirm each one.",
                "info",
            )

        queue = ",".join(str(i) for i in session_ids[1:])
        return redirect(url_for(
            "attendance.review",
            session_id=session_ids[0],
            queue=queue,
            total=n,
        ))

    return render_template(
        "attendance/take.html",
        courses=courses,
        selected=request.args.get("course_id", type=int),
        today=date.today().isoformat(),
    )


@bp.route("/session/<int:session_id>", methods=["GET", "POST"])
@login_required
def review(session_id):
    sess = _get_session(session_id)
    # queue and total travel as URL params so both GET and POST can read them
    queue = request.args.get("queue", "")
    total = request.args.get("total", 1, type=int)

    if request.method == "POST":
        present_ids = {int(i) for i in request.form.getlist("present")}
        for r in sess.records:
            new_status = "present" if r.student_id in present_ids else "absent"
            if new_status != r.status:
                r.status = new_status
                r.method = "manual"
                r.marked_at = datetime.utcnow()
        sess.confirmed = True
        db.session.commit()
        flash("Attendance saved.", "success")

        remaining = [i for i in queue.split(",") if i.strip()]
        if remaining:
            next_id = int(remaining[0])
            next_queue = ",".join(remaining[1:])
            return redirect(url_for(
                "attendance.review",
                session_id=next_id,
                queue=next_queue,
                total=total,
            ))
        return redirect(url_for("courses.view_course", course_id=sess.course_id))

    records = sorted(sess.records, key=lambda r: (r.status != "present", r.student.full_name))
    remaining_count = len([i for i in queue.split(",") if i.strip()])
    current_pos = total - remaining_count  # 1-based

    return render_template(
        "attendance/review.html",
        sess=sess,
        records=records,
        threshold=current_app.config["MATCH_THRESHOLD"],
        queue=queue,
        total=total,
        current_pos=current_pos,
    )


@bp.route("/session/<int:session_id>/delete", methods=["POST"])
@login_required
def delete_session(session_id):
    sess = _get_session(session_id)
    course_id = sess.course_id
    files = [p.filename for p in sess.photos]
    db.session.delete(sess)
    db.session.commit()
    delete_photo_files(files)
    flash("Session deleted.", "info")
    return redirect(url_for("courses.view_course", course_id=course_id))
