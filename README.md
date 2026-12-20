# SmartAttend — Face-Recognition Attendance System

A web application that takes classroom attendance automatically. The teacher takes a photo of the class, the system detects every face, recognises the registered students and marks them present. The teacher reviews the list, corrects any mistake and confirms.

**Stack:** Python · Flask · SQLite (Flask-SQLAlchemy) · OpenCV (YuNet face detector + SFace face recognizer) · HTML/CSS/JS

---

## 1. Installation

Requires **Python 3.9 – 3.12**. No GPU, dlib or C++ compiler needed.

```bash
# 1) open a terminal inside the smartattend folder
python -m venv venv

# 2) activate it
venv\Scripts\activate          # Windows
source venv/bin/activate       # macOS / Linux

# 3) install the libraries
pip install -r requirements.txt

# 4) download the two face models (~39 MB) into models/
python download_models.py

# 5) run
python run.py
```

Open **http://localhost:5001** and log in with:

| Username | Password |
|---|---|
| `admin` | `admin123` |

The app asks you to choose a new password at the first login. After 5 wrong passwords a username is blocked for 5 minutes.

### Install on a phone (iPhone and Android)

SmartAttend is a **Progressive Web App (PWA)**: it is installed from the browser, without an app store.

1. Start the server with `python run.py`. The computer must stay on and online.
2. Install **cloudflared**, Cloudflare's free tunnel program. No account is needed.
   * macOS with Homebrew: `brew install cloudflared`
   * Windows: `winget install --id Cloudflare.cloudflared`
   * Others: download it from the [cloudflared releases page](https://github.com/cloudflare/cloudflared/releases/latest)
3. In a second terminal, create an https link. Phones only allow the live camera on https.

   ```bash
   cloudflared tunnel --url http://localhost:5001
   ```

   If you downloaded the file yourself, use its path, e.g. `~/Downloads/cloudflared tunnel --url http://localhost:5001`.
4. Copy the link ending in `.trycloudflare.com` that the terminal prints. If it does not open at once, wait a minute and try again.
5. Open the link on the phone:
   * **iPhone (Safari):** Share → **Add to Home Screen**
   * **Android (Chrome):** menu ⋮ → **Install app** / **Add to Home screen**

The link **changes every time the tunnel starts**, and the icon only works with the link it was installed from, so delete the old icon and install the app again from the new link.

Class photos travel through Cloudflare, and anyone with the link can reach the login page. Change the default admin password before starting the tunnel, and press **Ctrl+C** in its terminal when you are done.

For development, `FLASK_DEBUG=1 python run.py` turns debug mode on (only reachable from your own computer). `PORT=8000` changes the port.

---

## 2. How to use (demo flow)

1. **Users** → create a teacher account (optional — admin can do everything).
2. **Courses** → **New course** (e.g. `CS301 — Artificial Intelligence`) and choose the teacher.
3. **Students** → **Add student** → tick the course and the **consent** box → **Save**.
4. **Register face**: upload or capture **3–5 photos** of the student (front, slightly left/right, with glasses if they wear them).
5. **Take Attendance** → choose the course → upload/capture 1–3 photos of the classroom → **Recognise & mark attendance**.
6. **Review**: recognised faces are green with the name, unknown faces are orange. Tick/untick students if needed → **Confirm & save**.
7. **Reports** → attendance matrix per course, percentage per student, red warning below 75 %, export to **Excel / CSV**, or print.

---

## 3. How it works

```
Enrollment:   photo ──► YuNet (find face + 5 landmarks) ──► align ──► SFace ──► 128-number embedding ──► SQLite
Attendance:   class photo ──► YuNet (all faces) ──► SFace embedding for each face
              ──► cosine similarity with every enrolled student of the course
              ──► best assignment with score ≥ threshold (0.363) → present   (one face ↔ one student)
              ──► annotated image + list ──► teacher reviews ──► saved
```

* **Face detection — YuNet:** a light CNN that finds faces of different sizes and returns 5 landmarks (eyes, nose, mouth corners).
* **Face recognition — SFace:** converts an aligned 112×112 face into a 128-dimensional vector (embedding). Photos of the same person give vectors pointing in nearly the same direction, so their **cosine similarity** is high.
* **Matching:** each student's embeddings are averaged into one vector and compared with every face. The **Hungarian algorithm** then finds the best one-to-one assignment in each photo, ignoring scores below the threshold, so one face can't mark two students and one student can't be matched twice.
* **Privacy:** enrollment photos are **not stored** — only the numeric embeddings. Students must give consent first, and withdrawing it deletes their face data. Classroom photos (annotated) are kept for the review. They are deleted with their session or course, and deleting a student deletes every photo showing their name.

---

## 4. Project structure

```
smartattend/
├── run.py                  # start the server
├── config.py               # settings (threshold, paths, admin account …)
├── download_models.py      # downloads the ONNX face models
├── requirements.txt
├── models/                 # face_detection_yunet_2023mar.onnx, face_recognition_sface_2021dec.onnx
├── instance/smartattend.db # SQLite database (created automatically)
├── uploads/                # annotated classroom photos
├── tests/                  # automated tests: pip install pytest && python -m pytest
└── app/
    ├── __init__.py         # app factory, DB, login, CSRF protection
    ├── models.py           # User, Student, FaceEmbedding, Course, ClassSession, SessionPhoto, Attendance
    ├── face_engine.py      # detection, embedding, matching, drawing boxes
    ├── utils.py            # permissions helpers
    ├── cli.py              # flask commands (create-user, reset-db)
    ├── routes/             # auth, main, students, courses, attendance, reports, users
    ├── templates/          # HTML pages (Jinja2)
    └── static/             # style.css, app.js (camera), sw.js + manifest + icons (installable app)
```

### Database (SQLite)

| Table | Purpose |
|---|---|
| `users` | admin and teacher accounts (hashed passwords) |
| `students` | student ID, name, email, consent |
| `face_embeddings` | 128-float vectors per student (BLOB) |
| `courses` + `enrollments` | courses and which students are in them |
| `class_sessions` | one lecture: date, faces detected, processing time, confirmed |
| `session_photos` + `photo_students` | annotated classroom images and whose names are on them |
| `attendance` | status (present/absent), similarity score, auto/manual |

---

## 5. Settings (config.py)

| Setting | Default | Meaning |
|---|---|---|
| `MATCH_THRESHOLD` | `0.363` | similarity needed to accept a match. Higher = fewer wrong matches, more missed students |
| `DETECTION_SCORE` | `0.75` | face detector confidence. Lower finds smaller/blurrier faces |
| `MAX_IMAGE_SIDE` | `2560` | big photos are resized to this for speed |
| `MIN_ATTENDANCE_PERCENT` | `75` | warning level in reports |

Useful commands:

```bash
flask --app run create-user ali 123456 --name "Ali Ahmed"        # new teacher
flask --app run create-user boss 123456 --admin                   # new admin
flask --app run reset-db                                          # delete all data
```

---

## 6. Evaluation (for the report)

Collect the numbers for your results chapter:

1. Register 15–30 classmates with 3–5 photos each.
2. Take 10+ classroom photos in different conditions (lighting, distance, angles, glasses, hijab).
3. For each session, compare the system's list with the real attendance and count:
   * **True positives** – present & recognised · **False negatives** – present but missed · **False positives** – wrong student marked
   * **Precision** = TP / (TP + FP) · **Recall** = TP / (TP + FN) · **Accuracy**
4. The review page shows the **processing time** for each session — compare it with calling names manually.
5. Try `MATCH_THRESHOLD` values such as 0.30, 0.363, 0.42 and report how precision/recall change.

## 7. Limitations & future work

* Faces that are very small (far back of a large hall), covered or turned away may be missed → take 2–3 photos from different positions; the teacher review fixes the rest.
* A printed photo of a student could fool the system → add **liveness / anti-spoofing** detection.
* The phone app needs a connection to the server; attendance can't be taken offline.
* Future: fixed classroom camera with automatic capture, integration with the university system, email alerts for students below the attendance limit.
