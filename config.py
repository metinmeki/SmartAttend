import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


class Config:
    # Signs the login cookies. If not set, a random key is created in instance/secret_key
    SECRET_KEY = os.environ.get("SECRET_KEY")
    SESSION_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_HTTPONLY = True

    # SQLite database file (created automatically in the instance/ folder)
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", "sqlite:///" + os.path.join(BASE_DIR, "instance", "smartattend.db")
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Where classroom photos (annotated) are stored
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
    MAX_CONTENT_LENGTH = 40 * 1024 * 1024  # 40 MB per request
    ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "bmp", "webp"}

    # Face models (download with: python download_models.py)
    MODELS_DIR = os.path.join(BASE_DIR, "models")
    DETECTOR_MODEL = os.path.join(MODELS_DIR, "face_detection_yunet_2023mar.onnx")
    RECOGNIZER_MODEL = os.path.join(MODELS_DIR, "face_recognition_sface_2021dec.onnx")

    # Face detection confidence (0..1). Lower finds more (smaller) faces but more false ones.
    DETECTION_SCORE = 0.75
    # Cosine similarity needed to accept a match. OpenCV recommends 0.363 for SFace.
    # Raise it (e.g. 0.42) to reduce wrong matches, lower it to reduce missed students.
    MATCH_THRESHOLD = 0.363
    # Very large photos are resized so the longest side is at most this (keeps it fast).
    MAX_IMAGE_SIDE = 2560

    # Students whose attendance falls below this percentage get a warning in reports.
    MIN_ATTENDANCE_PERCENT = 75

    # Default admin account created on first run (must be changed at first login)
    DEFAULT_ADMIN_USERNAME = "admin"
    DEFAULT_ADMIN_PASSWORD = "admin123"
