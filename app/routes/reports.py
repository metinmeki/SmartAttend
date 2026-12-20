import csv
import io
import re

from flask import Blueprint, abort, current_app, render_template, send_file
from flask_login import login_required
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from .. import db
from ..models import Course
from ..utils import can_access_course, visible_courses

bp = Blueprint("reports", __name__)


def build_report(course):
    """Matrix of students x confirmed sessions with totals."""
    sessions = sorted([s for s in course.sessions if s.confirmed], key=lambda s: (s.date, s.id))
    lookup = {(r.session_id, r.student_id): r.status for s in sessions for r in s.records}
    min_pct = current_app.config["MIN_ATTENDANCE_PERCENT"]
    rows = []
    for st in course.students:
        marks = [lookup.get((s.id, st.id)) for s in sessions]
        counted = [m for m in marks if m is not None]
        present = sum(1 for m in counted if m == "present")
        pct = round(100 * present / len(counted), 1) if counted else None
        rows.append({
            "student": st, "marks": marks, "present": present,
            "absent": len(counted) - present, "percent": pct,
            "warning": pct is not None and pct < min_pct,
        })
    return sessions, rows, min_pct


@bp.route("/")
@login_required
def index():
    return render_template("reports/index.html", courses=visible_courses())


@bp.route("/course/<int:course_id>")
@login_required
def course_report(course_id):
    course = db.get_or_404(Course, course_id)
    if not can_access_course(course):
        abort(403)
    sessions, rows, min_pct = build_report(course)
    return render_template("reports/course.html", course=course, sessions=sessions, rows=rows, min_pct=min_pct)


@bp.route("/course/<int:course_id>/export.<fmt>")
@login_required
def export(course_id, fmt):
    course = db.get_or_404(Course, course_id)
    if not can_access_course(course):
        abort(403)
    sessions, rows, min_pct = build_report(course)
    header = ["Student ID", "Name"] + [s.date.isoformat() for s in sessions] + ["Present", "Absent", "Attendance %"]
    data = []
    for r in rows:
        marks = ["P" if m == "present" else "A" if m == "absent" else "-" for m in r["marks"]]
        data.append([r["student"].student_code, r["student"].full_name] + marks +
                    [r["present"], r["absent"], r["percent"] if r["percent"] is not None else ""])

    safe_code = re.sub(r"[\\/*?:\[\]]", "-", course.code)  # not allowed in Excel sheet or file names
    filename = f"attendance_{safe_code}"
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(header)
        w.writerows(data)
        return send_file(io.BytesIO(buf.getvalue().encode("utf-8-sig")), mimetype="text/csv",
                         as_attachment=True, download_name=filename + ".csv")
    if fmt == "xlsx":
        wb = Workbook()
        ws = wb.active
        ws.title = safe_code[:31]
        ws.append([f"{course.code} — {course.name}"])
        ws["A1"].font = Font(bold=True, size=14)
        ws.append([])
        ws.append(header)
        for c in ws[3]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="1F3A68")
            c.alignment = Alignment(horizontal="center")
        red = PatternFill("solid", fgColor="F8D7DA")
        for i, row in enumerate(data):
            ws.append(row)
            if rows[i]["warning"]:
                for c in ws[ws.max_row]:
                    c.fill = red
        ws.column_dimensions["A"].width = 14
        ws.column_dimensions["B"].width = 28
        ws.append([])
        ws.append([f"Highlighted rows are below {min_pct}% attendance."])
        out = io.BytesIO()
        wb.save(out)
        out.seek(0)
        return send_file(out, as_attachment=True, download_name=filename + ".xlsx",
                         mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    abort(404)
