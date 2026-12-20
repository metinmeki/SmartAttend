import hashlib
from datetime import datetime, date

import numpy as np
from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from . import db, login_manager

# Many-to-many: which students are enrolled in which course
enrollments = db.Table(
    "enrollments",
    db.Column("student_id", db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"), primary_key=True),
    db.Column("course_id", db.Integer, db.ForeignKey("courses.id", ondelete="CASCADE"), primary_key=True),
)

# Which students' names are drawn on which classroom photo
photo_students = db.Table(
    "photo_students",
    db.Column("photo_id", db.Integer, db.ForeignKey("session_photos.id", ondelete="CASCADE"), primary_key=True),
    db.Column("student_id", db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"), primary_key=True),
)


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(16), nullable=False, default="teacher")  # admin | teacher
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    courses = db.relationship("Course", back_populates="teacher")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def get_id(self):
        """Login cookie = id + fingerprint of the password hash. SQLite can give a deleted user's
        id to a new account; the fingerprint stops an old cookie from opening that account."""
        return f"{self.id}-{hashlib.sha256(self.password_hash.encode()).hexdigest()[:20]}"

    @property
    def is_admin(self):
        return self.role == "admin"


@login_manager.user_loader
def load_user(user_id):
    number = user_id.split("-")[0]
    user = db.session.get(User, int(number)) if number.isdigit() else None
    return user if user and user.get_id() == user_id else None


class Student(db.Model):
    __tablename__ = "students"

    id = db.Column(db.Integer, primary_key=True)
    student_code = db.Column(db.String(32), unique=True, nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120))
    consent = db.Column(db.Boolean, default=False)  # student agreed to face registration
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    faces = db.relationship("FaceEmbedding", back_populates="student", cascade="all, delete-orphan")
    courses = db.relationship("Course", secondary=enrollments, back_populates="students")
    records = db.relationship("Attendance", back_populates="student", cascade="all, delete-orphan")
    photos = db.relationship("SessionPhoto", secondary=photo_students, back_populates="students")


class FaceEmbedding(db.Model):
    """A face signature (128 float numbers) - we store numbers, not the photo itself."""

    __tablename__ = "face_embeddings"

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    vector = db.Column(db.LargeBinary, nullable=False)
    quality = db.Column(db.Float)  # detection confidence of the enrollment photo
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    student = db.relationship("Student", back_populates="faces")

    def as_array(self):
        return np.frombuffer(self.vector, dtype=np.float32)

    @staticmethod
    def from_array(arr):
        return np.asarray(arr, dtype=np.float32).tobytes()


class Course(db.Model):
    __tablename__ = "courses"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(32), unique=True, nullable=False)
    name = db.Column(db.String(160), nullable=False)
    teacher_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    teacher = db.relationship("User", back_populates="courses")
    students = db.relationship(
        "Student", secondary=enrollments, back_populates="courses", order_by="Student.full_name"
    )
    sessions = db.relationship(
        "ClassSession", back_populates="course", cascade="all, delete-orphan", order_by="ClassSession.date.desc()"
    )


class ClassSession(db.Model):
    """One lecture where attendance was taken."""

    __tablename__ = "class_sessions"

    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.Integer, db.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False)
    date = db.Column(db.Date, default=date.today, nullable=False)
    title = db.Column(db.String(160))
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    confirmed = db.Column(db.Boolean, default=False)
    faces_detected = db.Column(db.Integer, default=0)
    unknown_faces = db.Column(db.Integer, default=0)
    processing_seconds = db.Column(db.Float, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    course = db.relationship("Course", back_populates="sessions")
    created_by = db.relationship("User")
    records = db.relationship("Attendance", back_populates="session", cascade="all, delete-orphan")
    photos = db.relationship("SessionPhoto", back_populates="session", cascade="all, delete-orphan")

    @property
    def present_count(self):
        return sum(1 for r in self.records if r.status == "present")


class SessionPhoto(db.Model):
    __tablename__ = "session_photos"

    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey("class_sessions.id", ondelete="CASCADE"), nullable=False)
    filename = db.Column(db.String(255), nullable=False)  # annotated image, relative to UPLOAD_FOLDER

    session = db.relationship("ClassSession", back_populates="photos")
    students = db.relationship("Student", secondary=photo_students, back_populates="photos")


class Attendance(db.Model):
    __tablename__ = "attendance"
    __table_args__ = (db.UniqueConstraint("session_id", "student_id"),)

    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey("class_sessions.id", ondelete="CASCADE"), nullable=False)
    student_id = db.Column(db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    status = db.Column(db.String(16), nullable=False, default="absent")  # present | absent
    similarity = db.Column(db.Float)  # best match score from face recognition
    method = db.Column(db.String(16), default="auto")  # auto | manual
    marked_at = db.Column(db.DateTime, default=datetime.utcnow)

    session = db.relationship("ClassSession", back_populates="records")
    student = db.relationship("Student", back_populates="records")
