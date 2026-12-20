"""
Face detection + recognition using OpenCV only (no dlib / no GPU needed).

  * Detection:   YuNet  (cv2.FaceDetectorYN)   - finds faces and 5 landmarks
  * Recognition: SFace  (cv2.FaceRecognizerSF) - turns an aligned face into a
                 128-number embedding. Two photos of the same person give
                 embeddings with high cosine similarity.
"""
import os
import threading

import cv2
import numpy as np
from flask import current_app
from scipy.optimize import linear_sum_assignment

_engine = None
_lock = threading.Lock()


class ModelsMissingError(RuntimeError):
    pass


class FaceEngine:
    def __init__(self, detector_path, recognizer_path, score_threshold=0.75, max_side=2560):
        for p in (detector_path, recognizer_path):
            if not os.path.exists(p) or os.path.getsize(p) < 100_000:
                raise ModelsMissingError(
                    f"Model file missing: {os.path.basename(p)}. Run:  python download_models.py"
                )
        self.detector = cv2.FaceDetectorYN.create(detector_path, "", (320, 320), score_threshold, 0.3, 5000)
        self.recognizer = cv2.FaceRecognizerSF.create(recognizer_path, "")
        self.max_side = max_side
        self.lock = threading.Lock()  # OpenCV DNN objects are not thread-safe

    # ---------- helpers ----------
    @staticmethod
    def read_image(file_bytes):
        """Decode uploaded bytes into a BGR image (or None)."""
        arr = np.frombuffer(file_bytes, dtype=np.uint8)
        return cv2.imdecode(arr, cv2.IMREAD_COLOR)

    def _limit_size(self, img):
        h, w = img.shape[:2]
        scale = self.max_side / max(h, w)
        if scale < 1:
            img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
        return img

    # ---------- core ----------
    def detect(self, img):
        """Return (image_used, faces). faces is an N x 15 array: x, y, w, h, 10 landmark coords, score."""
        img = self._limit_size(img)
        h, w = img.shape[:2]
        with self.lock:
            self.detector.setInputSize((w, h))
            _, faces = self.detector.detect(img)
        if faces is None:
            faces = np.zeros((0, 15), dtype=np.float32)
        return img, faces

    def embed(self, img, face):
        """Aligned face -> L2-normalised 128-d embedding."""
        with self.lock:
            aligned = self.recognizer.alignCrop(img, face)
            feat = self.recognizer.feature(aligned)
        feat = feat.flatten().astype(np.float32)
        return feat / (np.linalg.norm(feat) + 1e-10)

    def enroll_embedding(self, img):
        """For a registration photo: use the largest face. Returns (embedding, score) or (None, reason)."""
        img, faces = self.detect(img)
        if len(faces) == 0:
            return None, "No face found in the photo."
        areas = faces[:, 2] * faces[:, 3]
        face = faces[int(np.argmax(areas))]
        if face[2] < 40 or face[3] < 40:
            return None, "Face is too small. Take the photo closer."
        return self.embed(img, face), float(face[14])

    def analyse_class_photo(self, img):
        """Detect every face in a classroom photo and compute its embedding."""
        img, faces = self.detect(img)
        embeddings = [self.embed(img, f) for f in faces]
        return img, faces, embeddings


def get_engine():
    """Load the models once and reuse them."""
    global _engine
    if _engine is None:
        with _lock:
            if _engine is None:
                cfg = current_app.config
                _engine = FaceEngine(
                    cfg["DETECTOR_MODEL"],
                    cfg["RECOGNIZER_MODEL"],
                    cfg["DETECTION_SCORE"],
                    cfg["MAX_IMAGE_SIDE"],
                )
    return _engine


def match_faces(face_embeddings, students, threshold):
    """
    Match detected faces to enrolled students.

    Uses per-student mean embeddings for robustness, then applies the Hungarian
    algorithm for a globally optimal one-to-one face-to-student assignment
    (better than greedy when two students look similar).

    face_embeddings: list of 128-d vectors from the class photo
    students: list of Student objects (with .faces)
    Returns (matches, best_scores)
      matches:     {face_index: (student_id, score)}  one face <-> one student
      best_scores: {student_id: best similarity score seen for that student}
    """
    enrolled = [(s.id, s.faces) for s in students if s.consent and s.faces]
    matches, best_scores = {}, {}
    if not face_embeddings or not enrolled:
        return matches, best_scores

    student_ids = [sid for sid, _ in enrolled]

    # Build one mean embedding per student (L2-normalised)
    mean_vecs = []
    for _, faces in enrolled:
        vecs = np.vstack([fe.as_array() for fe in faces]).astype(np.float32)
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-10
        mv = vecs.mean(axis=0)
        mv /= np.linalg.norm(mv) + 1e-10
        mean_vecs.append(mv)

    F = np.vstack(face_embeddings)           # (n_faces, 128)
    M = np.vstack(mean_vecs)                 # (n_students, 128)
    sims = (F @ M.T).astype(float)           # (n_faces, n_students) cosine similarities

    # Best similarity per student across all detected faces (shown in review UI)
    for si, sid in enumerate(student_ids):
        best_scores[sid] = float(sims[:, si].max())

    # Globally optimal assignment via Hungarian algorithm. Scores below the threshold count
    # as 0, so a pair that would be rejected anyway can never push out a valid match.
    usable = np.where(sims >= threshold, sims, 0.0)
    row_ind, col_ind = linear_sum_assignment(usable, maximize=True)
    for fi, si in zip(row_ind, col_ind):
        score = float(sims[fi, si])
        if score >= threshold:
            matches[fi] = (student_ids[si], score)

    return matches, best_scores


def draw_results(img, faces, matches, names):
    """Draw boxes: green + name for recognised students, plain orange box for unknown faces."""
    out = img.copy()
    thickness = max(2, int(round(max(out.shape[:2]) / 800)))
    base_scale = max(0.45, max(out.shape[:2]) / 2200)
    for i, f in enumerate(faces):
        x, y, w, h = [int(v) for v in f[:4]]
        if i not in matches:
            cv2.rectangle(out, (x, y), (x + w, y + h), (0, 140, 255), thickness)
            continue
        sid, score = matches[i]
        color = (60, 170, 60)
        label = f"{names.get(sid, sid)} ({score:.2f})"
        cv2.rectangle(out, (x, y), (x + w, y + h), color, thickness)
        font_scale = min(base_scale, max(0.4, w / 110))  # keep labels near the face size
        (tw, th), base = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, 1)
        ty = max(th + 6, y - 4)
        cv2.rectangle(out, (x, ty - th - 6), (x + tw + 6, ty + base - 2), color, -1)
        cv2.putText(out, label, (x + 3, ty - 3), cv2.FONT_HERSHEY_SIMPLEX, font_scale, (255, 255, 255), 1, cv2.LINE_AA)
    return out
