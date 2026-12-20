"""Run with:  pip install pytest && python -m pytest      (uses a temporary database)"""
import io
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app, db  # noqa: E402
from app.face_engine import match_faces  # noqa: E402
from app.models import Attendance, ClassSession, Course, FaceEmbedding, SessionPhoto, Student, User  # noqa: E402
from app.routes import auth  # noqa: E402
from config import Config  # noqa: E402

THRESHOLD = 0.363


def unit(*values):
    v = np.zeros(128, dtype=np.float32)
    v[: len(values)] = values
    v[127] = np.sqrt(max(0, 1 - float(v @ v)))
    return v


class FakeStudent:
    def __init__(self, sid, vector, consent=True):
        self.id, self.consent = sid, consent
        self.faces = [FaceEmbedding(vector=FaceEmbedding.from_array(vector))]


@pytest.fixture
def app(tmp_path):
    class TestConfig(Config):
        TESTING = True
        TESTING_NO_CSRF = True
        SECRET_KEY = "test"
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path}/test.db"
        UPLOAD_FOLDER = str(tmp_path / "uploads")

    auth._failures.clear()
    app = create_app(TestConfig)
    with app.app_context():
        for name in ("sara", "omar"):
            u = User(username=name, full_name=name.title(), role="teacher")
            u.set_password("secret1")
            db.session.add(u)
        db.session.flush()
        s = Student(student_code="S1", full_name="Ali", consent=True)
        s.faces = [FaceEmbedding(vector=FaceEmbedding.from_array(unit(1)), quality=0.9)]
        c = Course(code="CS1", name="AI", teacher=User.query.filter_by(username="sara").one())
        c.students = [s]
        db.session.add(c)
        User.query.filter_by(username="admin").one().set_password("changed1")
        db.session.commit()
    return app


def login(app, username, password="secret1"):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": password})
    return client


# ---- matching ----
def test_rejected_pair_does_not_push_out_a_valid_match():
    # Face 0 is student 1 (0.40). Face 1 is a stranger who scores very low with student 2.
    # Maximising the raw total would pick 0.35 + 0.10 over 0.40 - 0.50 and lose student 1.
    students = [FakeStudent(1, unit(1)), FakeStudent(2, unit(0, 1))]
    faces = [unit(0.40, 0.35), unit(0.10, -0.50)]
    matches, _ = match_faces(faces, students, THRESHOLD)
    assert {f: sid for f, (sid, _) in matches.items()} == {0: 1}


def test_one_face_matches_only_one_student():
    students = [FakeStudent(1, unit(1)), FakeStudent(2, unit(0.9, 0.1))]
    matches, _ = match_faces([unit(1)], students, THRESHOLD)
    assert len(matches) == 1


def test_student_without_consent_is_never_matched():
    assert match_faces([unit(1)], [FakeStudent(1, unit(1), consent=False)], THRESHOLD) == ({}, {})


# ---- attendance ----
def test_unreadable_photo_creates_no_session(app):
    client = login(app, "sara")
    client.post("/attendance/take", data={"course_id": "1", "mode": "face", "photos": (io.BytesIO(b"x"), "a.jpg")})
    with app.app_context():
        assert ClassSession.query.count() == 0


def test_manual_attendance_can_be_confirmed(app):
    client = login(app, "sara")
    client.post("/attendance/take", data={"course_id": "1", "mode": "manual"})
    client.post("/attendance/session/1", data={"present": "1"})
    with app.app_context():
        sess = db.session.get(ClassSession, 1)
        assert sess.confirmed and sess.present_count == 1


def test_withdrawing_consent_deletes_face_data(app):
    client = login(app, "admin", "changed1")
    client.post("/students/1/edit", data={"student_code": "S1", "full_name": "Ali", "courses": "1"})
    with app.app_context():
        assert FaceEmbedding.query.count() == 0


# ---- permissions ----
def test_teacher_sees_only_own_students(app):
    assert login(app, "sara").get("/students/1").status_code == 200
    other = login(app, "omar")
    assert other.get("/students/1").status_code == 403
    assert other.get("/courses/1").status_code == 403
    assert other.get("/students/").status_code == 403


# ---- login security ----
def test_default_password_must_be_changed(app):
    with app.app_context():
        User.query.filter_by(username="admin").one().set_password("admin123")
        db.session.commit()
    client = login(app, "admin", "admin123")
    assert client.get("/dashboard").location == "/change-password"
    client.post("/change-password", data={"current": "admin123", "new": "admin123", "confirm": "admin123"})
    assert client.get("/dashboard").status_code == 302
    client.post("/change-password", data={"current": "admin123", "new": "better99", "confirm": "better99"})
    assert client.get("/dashboard").status_code == 200


def test_login_is_blocked_after_five_wrong_passwords(app):
    client = app.test_client()
    for _ in range(5):
        client.post("/login", data={"username": "sara", "password": "wrong"})
    assert client.post("/login", data={"username": "sara", "password": "secret1"}).status_code == 429


def test_old_cookie_does_not_open_a_new_account_with_the_same_id(app):
    old = login(app, "omar")
    assert old.get("/dashboard").status_code == 200
    admin = login(app, "admin", "changed1")
    with app.app_context():
        omar_id = User.query.filter_by(username="omar").one().id
    admin.post(f"/users/{omar_id}/delete")
    admin.post("/users/new", data={"username": "new", "full_name": "New", "password": "secret1", "role": "admin"})
    with app.app_context():
        assert User.query.filter_by(username="new").one().id == omar_id  # SQLite reused the id
    assert old.get("/dashboard").status_code == 302


def test_password_change_keeps_this_login_and_ends_others(app):
    here, other = login(app, "sara"), login(app, "sara")
    here.post("/change-password", data={"current": "secret1", "new": "secret2", "confirm": "secret2"})
    assert here.get("/dashboard").status_code == 200
    assert other.get("/dashboard").status_code == 302


# ---- deleting photos ----
def add_photo(app, name, labelled, similarity=0.9):
    """One session with one photo. labelled=False is a photo from before names were tracked."""
    path = os.path.join(app.config["UPLOAD_FOLDER"], name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "wb").close()
    s = db.session.get(Student, 1)
    db.session.add(ClassSession(
        course_id=1,
        photos=[SessionPhoto(filename=name, students=[s] if labelled else [])],
        records=[Attendance(student=s, similarity=similarity)],
    ))
    db.session.commit()
    return path


def test_deleting_course_deletes_its_photos(app):
    with app.app_context():
        path = add_photo(app, "sessions/1/a.jpg", labelled=True)
    login(app, "admin", "changed1").post("/courses/1/delete")
    assert not os.path.exists(path) and not os.path.exists(os.path.dirname(path))


def test_deleting_student_deletes_only_photos_with_their_name(app):
    with app.app_context():
        new = add_photo(app, "sessions/1/new.jpg", labelled=True)
        old = add_photo(app, "sessions/2/old.jpg", labelled=False)
        unrelated = add_photo(app, "sessions/3/other.jpg", labelled=False, similarity=0.1)
    login(app, "admin", "changed1").post("/students/1/delete")
    assert not os.path.exists(new) and not os.path.exists(old)
    assert os.path.exists(unrelated)
    with app.app_context():
        assert SessionPhoto.query.count() == 1 and ClassSession.query.count() == 3


# ---- import and export ----
def test_csv_import_with_missing_columns(app):
    admin = login(app, "admin", "changed1")
    students = b"student_code,full_name,email,consent,courses\nS2,Omar\nS3\n"
    users = b"username,full_name,password,role\nlina,Lina,secret1\nbad,Bad\n"
    assert admin.post("/students/import", data={"csv_file": (io.BytesIO(students), "s.csv")}).status_code == 302
    assert admin.post("/users/import", data={"csv_file": (io.BytesIO(users), "u.csv")}).status_code == 302
    with app.app_context():
        assert [s.student_code for s in Student.query.order_by(Student.id)] == ["S1", "S2"]
        assert User.query.filter_by(username="lina").one().role == "teacher"
        assert User.query.filter_by(username="bad").first() is None


def test_export_with_special_characters_in_course_code(app):
    with app.app_context():
        db.session.get(Course, 1).code = "CS/30[1]:*?"
        db.session.commit()
    client = login(app, "sara")
    assert client.get("/reports/course/1/export.xlsx").status_code == 200
    assert client.get("/reports/course/1/export.csv").status_code == 200


# ---- installable app ----
def test_pwa_files_are_public(app):
    client = app.test_client()
    manifest = client.get("/manifest.webmanifest")
    assert manifest.mimetype == "application/manifest+json"
    for icon in manifest.get_json(force=True)["icons"]:
        assert client.get(icon["src"]).status_code == 200
    assert client.get("/sw.js").status_code == 200
    assert client.get("/static/offline.html").status_code == 200
