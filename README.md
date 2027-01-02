# 🎓 SmartClass – Smart Attendance System

> Making attendance faster using AI.

[![Railway Deployment](https://img.shields.io/badge/Hosted%20on-Railway-0B0D0E?style=flat&logo=railway&logoColor=white)](https://web-production-6480154d.up.railway.app/)

🚀 **Live App:** [https://web-production-6480154d.up.railway.app/](https://web-production-6480154d.up.railway.app/)

SmartClass is a classroom attendance system built with **Python**, **Streamlit**, **FastAPI**, and **Supabase**. The live Railway profile has a public web app, a private authenticated data API, and the dlib face-recognition flow. Legacy voice inference and the newer ONNX face/voice worker are present in the repository but are not part of the live Railway profile. Face login has an anti-spoofing check that stops many phone and monitor screens but does not reliably stop printed photos or video replays; see [Honest Threat Model and Limitations](#honest-threat-model-and-limitations). Students can join classes through QR codes and share links.

---

## 📑 Table of Contents

1. [Features](#-features)
2. [Tech Stack](#-tech-stack)
3. [Architecture](#architecture)
4. [How It Works](#how-it-works)
5. [Project Structure](#-project-structure)
6. [Installation & Setup](#-installation--setup)
7. [Configuration](#-configuration)
8. [Deployment](#-deployment)
9. [Database Schema](#database-schema)
10. [Running the App](#running-the-app)
11. [Usage Guide](#-usage-guide)
12. [Privacy & Legal (DPDP / GDPR)](#-privacy--legal-dpdp--gdpr)
13. [Dev Container / Codespaces](#-dev-container--codespaces)
14. [Troubleshooting](#-troubleshooting)
15. [Honest Threat Model and Limitations](#honest-threat-model-and-limitations)
16. [Future Improvements](#-future-improvements)
17. [Contributing](#-contributing)
18. [License](#-license)

---

## ✨ Features

### 🏠 Role-Based Access
- **Home screen** where users choose to continue as a **Teacher** or a **Student**.
- Separate **Teacher** and **Student** dashboards with session-based login state and a sidebar for navigation.
- Teacher accounts use a username + **Argon2id-hashed password** (minimum 6 characters; legacy bcrypt hashes are re-hashed on login).

### 🧑‍🏫 Teacher Features
- **Manage subjects**: create subjects (code, name, section) and delete them (cascades to enrollments and attendance logs).
- **Take attendance by face**: upload or capture multiple classroom photos, then analyze them in one batch.
- **Review before saving**: a report dialog shows present/absent counts and attendance percentage before anything is written to the database.
- **Share a class**: every subject has a join code, a shareable link and a colour-themed **QR code**.
- **Attendance records**: session-wise cards with attendance percentage, summary tiles (sessions, total logs, present entries, average attendance), and a per-session drill-down.
- **Manual corrections**: from a session's detail view, flip any student between **Present** and **Absent**.
- **Delete attendance session**: remove a class session and all students' attendance entries for it after confirming.

### 🧑‍🎓 Student Features
- **FaceID login** with liveness screening, or **Student ID + PIN** login.
- **Non-biometric fallback:** a student never has to use face or voice — Student ID + PIN login and teacher manual marking work with no penalty and no difference in the attendance record (GDPR Art. 9 / AEPD guidance; see [Privacy](#-privacy--legal-dpdp--gdpr)).
- **Self-registration** on first face scan: name and 4–6 character PIN. Registration shows a plain-language privacy notice, records consent, and applies an under-18 parent/guardian consent gate.
- **My data & privacy:** every student can see what data is held about them (Sec. 11), withdraw biometric consent (Sec. 6(4)), and self-service **"Delete My Biometric Data"** (Sec. 12(2)) — a real delete of face/voice templates, not a flag.
- **Auto-enrol** by opening a join link (`?join-code=XXXX`) or scanning the teacher's QR code, or enter a subject code manually.
- View enrolled subjects, total classes, and a timestamped **attended / absent history** for each subject.
- Unenroll from a subject at any time — with a confirmation step.

### 🤖 AI / Biometric Features
- **Face recognition** with dlib's 68-point landmarks and ResNet encoder, producing L2-normalised 128-D descriptors. The encoder runs on ONNX Runtime with dlib's own weights; YuNet finds the faces in class photos and dlib's HOG detector does so for login and registration (see `src/pipelines/models/README.md`).
  - Single-face login uses a fast upright scan.
  - Classroom photos add **micro-tilt passes (±15°)** to catch tilted heads, with duplicate suppression by descriptor distance.
  - Matching uses a strict Euclidean threshold (default `0.38`) and is **scoped to students enrolled in the selected subject**, which avoids false matches against students from other classes.
  - Templates are loaded once per class and kept in memory until a profile changes.
- **Liveness screening** on face login and registration: the MiniFASNet anti-spoofing models, plus checks for glare and Moiré patterns. It stops many phone and monitor screens. **It does not reliably block printed photos or video replays**, and a pass is not proof of a live person. See [Honest Threat Model and Limitations](#honest-threat-model-and-limitations).

### 🔗 Join Links & QR Codes
- Deep-link support: opening the app with `?join-code=<code>` switches to the student flow and shows the **auto-enrol dialog** once the student is logged in.
- QR codes are generated with **segno**. Set `APP_URL` in secrets to control the base URL embedded in links and QR codes.

### 📤 Exports, Emails & Admin Analytics
- **CSV and PDF export** of attendance records, for all subjects or the selected one. Names outside Latin-1 print as `?` in the PDF; the CSV keeps them.
- **Low-attendance emails:** a teacher opens a subject's attendance list and emails every student below 75%. Each student is emailed at most once every 24 hours per subject. Needs `RESEND_API_KEY` and `EMAIL_FROM` on the API.
- **Admin dashboard** at `/admin`: school-wide totals, weekly trend and per-subject figures, with no individual students. Limited to `ADMIN_EMAILS` plus an authenticator app.
- **Installable app:** use the browser's "Install" or "Add to Home Screen". It needs a connection; there is no offline mode.

### 🎨 UI / UX
- **Light and dark themes** with a toggle on every screen.
- Animated gradient buttons, themed dialogs with banners, and responsive/mobile-friendly styling.
- Collapsed sidebar by default, custom page title and favicon.
- Streamlit's deploy button, main menu and footer are hidden for a polished look.

### 🛡️ Reliability & Compatibility
- Supabase calls are wrapped in an **exponential-backoff retry** decorator for transient network errors.
- Built-in `pkg_resources` shim so the app still runs on newer Python versions where `pkg_resources` is no longer bundled (needed by `face_recognition_models`).
- **Resolved dependency lock files are available** (`requirements-ui.lock` and `worker/requirements.lock`), generated with `uv pip compile --python-version 3.11`. The Docker images currently install from their direct requirement manifests; use the lock files in container builds for fully repeatable installs. `onnxruntime` is used by the web image and the optional worker, not by the Railway API image.
- **Streamlit XSRF and CORS protection stay on** (`.streamlit/config.toml`); the dev container no longer disables them (audit 44).
- **CI** (`.github/workflows/ci.yml`): ruff, mypy (advisory), bandit, pip-audit, pytest on Python 3.11.

---

## 🧰 Tech Stack

| Layer | Technology |
|---|---|
| Language | Python 3.11 |
| Web framework | [Streamlit](https://streamlit.io/) + [FastAPI](https://fastapi.tiangolo.com/) |
| Database / Backend | [Supabase](https://supabase.com/) (Postgres + pgvector + Auth + RLS) |
| Face recognition | YuNet / `dlib-bin` HOG + 68-point landmarks + dlib ResNet descriptors on ONNX Runtime (128-D), matching the existing student templates; the ONNX worker path awaits 512-D enrollment support |
| Voice recognition | Not in the app. The optional worker has code for it (`speechbrain`, `pyannote.audio`, ONNX/AASIST) |
| Data / numerics | `numpy`, `pandas` |
| Authentication | Google-first via Supabase Auth (`st.login` OIDC bridge); PINs/passwords hashed with Argon2id (`argon2-cffi`, OWASP) — legacy bcrypt hashes are transparently re-hashed on login |
| QR code generation | `segno` |
| Image handling | `pillow` |

---

## 🏗️ Architecture <a id="architecture"></a>

```mermaid
flowchart LR
    Student["Student / Teacher<br/>(browser)"] --> UI["Streamlit UI<br/>Dockerfile.ui"]
    UI -->|Bearer JWT + internal token| API["Private FastAPI data API<br/>Dockerfile.api"]
    API -->|user JWT; RLS enforced| SB["Supabase Auth + Postgres<br/>students / subjects / attendance"]
    UI -->|current 128-D face flow| FACE["dlib face recognition"]
    API -.->|separate; not in current Railway profile| WORKER["Optional ONNX face/voice worker<br/>Dockerfile.worker"]
```

- **Railway web image** (`Dockerfile.ui`, `requirements-ui.txt`): public Streamlit UI, dlib face enrollment and matching, and the UI-to-API client.
- **Railway API image** (`Dockerfile.api`, `requirements-api.txt`): private authenticated REST routes under `/api/v1`; health check at `/healthz`. User JWTs are forwarded so Supabase RLS remains active. The service-role key is held by this API service only.
- **Optional worker image** (`Dockerfile.worker`, `worker/requirements.txt`): separate ONNX face and voice inference code with `/jobs`, `/readyz`, and model verification endpoints. It is not deployed in the current Railway profile and requires model artifacts described in [worker/README.md](worker/README.md).
- **Database:** Supabase Auth and PostgreSQL with RLS and pgvector support. The repository contains migrations 001–020; check the live project migration status before relying on a feature.
- **Raw media:** project documentation describes in-memory handling and deletion after inference. Review each active path and its deployed configuration when assessing retention. See `docs/privacy/dpia.md`.

---

## ⚙️ How It Works <a id="how-it-works"></a>

1. **Registration**: a student reads the privacy notice, gives consent, and (if 18+) enrolls a face template through the dlib flow. The current face flow stores a 128-D dlib template in `students.face_embedding`; the optional worker's 512-D gallery is not populated by this enrollment flow.
2. **Class creation**: a teacher creates a subject and gets a join code, link and QR code.
3. **Enrolment**: students enter the code, open the link or scan the QR code; the `auto_enroll` dialog confirms and enrols them.
4. **Attendance**: the teacher adds classroom photos for the dlib face scan. Face matches are scoped to the subject roster. Students can also use PIN login and teachers can make manual corrections.
5. **Confirmation**: the teacher reviews the report and saves it. Each session is stored as one `attendance_logs` row per enrolled student, sharing a timestamp.
6. **Reports**: teachers see per-session breakdowns and can correct entries; students see their attended and absent sessions per subject. Absences for sessions held before a student enrolled are computed at view time rather than stored.

---

## 📂 Project Structure

```
Smart_Attendance/
├── .devcontainer/            # Dev container / Codespaces configuration
├── .github/workflows/ci.yml  # CI: ruff, mypy, bandit, pip-audit, pytest
├── .streamlit/               # config.toml (XSRF/CORS on), secrets.toml.example
├── docs/deployment/          # Railway service and environment configuration
├── docs/privacy/             # privacy-notice.md, dpia.md, cancelable-templates.md
├── migrations/               # 001-020 (016: low-attendance emails, admin analytics; 017: teacher approval; 018: atomic attendance save; 019: class face templates; 020: subject and audit rules, safe re-save)
├── img/                      # Home page artwork
├── static/                   # Fonts, small logos, install manifest and icons (served publicly)
├── scripts/                  # evaluate_biometrics.py, pin_hash_helper.py
├── src/
│   ├── database/
│   │   ├── config.py         # Supabase clients, request JWT binding, retry policy
│   │   ├── db.py             # Database queries; transactional subject delete
│   │   ├── rest_db.py        # FastAPI-backed data facade for the Streamlit UI
│   │   ├── privacy.py        # Phase 3: consent, parental gate, erasure
│   │   └── vector.py         # pgvector match_faces (+ template-access audit)
│   ├── pipelines/            # dlib face matching (worker is the Phase 2 path)
│   ├── screen/               # home / teacher / student screens (+ auth, dialogs)
│   ├── components/           # Reusable UI components and dialogs
│   └── ui/                   # data_api, base_layout, uploads
├── tests/                    # pytest incl. tests/test_phase3_privacy.py
├── worker/                   # FastAPI ML worker (ONNX face/voice + PAD)
├── app.py                    # Application entry point and routing
├── docker-compose.yml        # UI + worker (healthchecks on /healthz)
├── Dockerfile.ui / Dockerfile.api / Dockerfile.worker
├── requirements-api.txt      # Lightweight Railway data API dependencies
├── requirements-ui.txt / requirements-ui.lock   # UI deps (locked, Python 3.11)
├── worker/requirements.txt / worker/requirements.lock
├── requirements.txt          # Local-dev deps
├── .env.example
├── LICENSE                   # MIT
├── pyproject.toml            # ruff / mypy / bandit config
├── .gitignore
└── README.md
```

---

## 🚀 Installation & Setup

### Prerequisites
- Python 3.11
- `pip` and (recommended) `venv`
- A free [Supabase](https://supabase.com/) project
- A webcam (for capturing faces)
- On some systems, `cmake` and a C++ compiler may be required for `dlib` (the prebuilt `dlib-bin` package usually avoids this)

### Steps

```bash
# 1. Clone the repository
git clone https://github.com/namankrag/Smart_Attendance.git
cd Smart_Attendance

# 2. Create and activate a virtual environment
python -m venv venv
# macOS / Linux
source venv/bin/activate
# Windows
venv\Scripts\activate

# 3. Install dependencies (locked, Python 3.11 — see requirements-ui.lock)
pip install -r requirements-ui.lock
```

---

## 🔐 Configuration

Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and fill in real values. Keys are **top-level** (not nested in a section):

```toml
SUPABASE_URL = "YOUR_SUPABASE_URL"
SUPABASE_KEY = "YOUR_SUPABASE_ANON_KEY"
DATA_API_URL = "http://127.0.0.1:8000"  # not localhost: Windows tries IPv6 first (~2 s per call)
API_INTERNAL_TOKEN = "THE_SAME_LONG_RANDOM_VALUE_AS_IN_DOT_ENV"
```

The `[auth]` section exposes both `id` and `access` tokens for the Google-to-Supabase session bridge. The internal token authenticates the server-side UI adapter; it is not a Supabase credential. `DATA_API_URL` points to the FastAPI data API. Docker Compose uses `http://worker:8000`; Railway uses the private API service domain.

New teachers register themselves with an `@bmsce.ac.in` Google account (students need one too; see `COLLEGE_EMAIL_DOMAIN` in `src/database/config.py`). Their Google email and details are saved in `teacher_requests`, and the account works only after an administrator (`ADMIN_EMAILS`) approves it on `/admin`. Existing teachers are not affected.

> ⚠️ `SUPABASE_KEY` is the **anon key only**. The service-role key bypasses Row Level Security and must never be placed in Streamlit secrets; it belongs in the private API service environment. Never commit secrets: `.streamlit/secrets.toml` and `.env` are gitignored; only example files are checked in.

For local runs, share links default to `https://attend-dev.streamlit.app` when `APP_URL` is unset. The Railway startup script derives `APP_URL` from the assigned public domain.

For local Docker runs, copy `.env.example` to `.env` and use the same random `API_INTERNAL_TOKEN` in both files. Worker credentials in `.env` go only to the worker; Compose passes only the internal token and API URL to the UI.

---

## 🚢 Deployment

> **Status: deployed on Railway.** The public Streamlit app is [web-production-6480154d.up.railway.app](https://web-production-6480154d.up.railway.app/). The deployment has a public `web` service and a private `api` service. It uses the existing Supabase project.

- **Web service:** `Dockerfile.ui`; Streamlit UI and the dlib face flow; health check at `/_stcore/health`.
- **Data API:** `Dockerfile.api`; authenticated FastAPI routes under `/api/v1`; private Railway networking; health check at `/healthz`.
- **Google sign-in:** Streamlit OIDC is configured through Railway variables. The Google OAuth client needs both the Railway callback `https://web-production-6480154d.up.railway.app/oauth2callback` and the Supabase callback `https://<project-ref>.supabase.co/auth/v1/callback` in its authorized redirect URIs.
- **Not in this deployment:** the ONNX face/voice worker. The web service currently uses dlib 128-D face templates. The worker requires external model artifacts and a separate deployment.

See [docs/deployment/railway.md](docs/deployment/railway.md) for the service split and variable names. Keep all secret values in Railway's Variables view; do not copy them into Git.

Before using the service with real student data, confirm the Supabase project has the required migrations applied, complete the privacy contact and legacy date-of-birth follow-ups noted in `docs/privacy/`, and review biometric limitations below. Do not run migrations from the app.

For the full local UI + worker stack, use `docker compose up --build` (UI on :8501, worker on :8000). That Compose profile is different from Railway and needs the worker model files listed in [worker/README.md](worker/README.md).

---

## 🗄️ Database Schema <a id="database-schema"></a>

Apply the migrations in `migrations/` (001–020) — the table below is a summary, not the DDL. Key tables:

| Table | Columns |
|---|---|
| `teachers` | `teacher_id` (UUID PK), `username` (unique), `password` (Argon2id hash), `name`, `email`, `auth_user_id` |
| `teacher_requests` | `auth_user_id` (PK), `email`, `username` (unique), `password` (Argon2id hash), `name`, `requested_at`; service role only |
| `students` | `student_id` (UUID PK), `usn` (unique), `name`, `pin_hash` (Argon2id, NOT NULL after 002), `date_of_birth`, `auth_user_id` |
| `face_embeddings` / `voice_embeddings` | `student_id` (FK), `embedding` (pgvector 512-d / 192-d), `model_version`, `created_at` |
| `consent_records` | `student_id`, `purpose`, `notice_version`, `granted`, `granted_at` |
| `parental_consents` | `student_id`, `guardian_name`, `verification_method`, `verified_by_teacher_id`, `verified_at` |
| `subjects` | `subject_id` (UUID PK), `subject_code`, `name`, `section`, `teacher_id` (FK), `join_code` (unique) |
| `subject_students` | `student_id` (FK), `subject_id` (FK), `enrolled_at` |
| `attendance_sessions` | `session_id` (UUID PK), `subject_id`, `teacher_id`, `method`, `started_at` |
| `attendance_logs` | `id` (BIGINT PK), `session_id`, `student_id`, `subject_id`, `timestamp`, `is_present`, `UNIQUE (session_id, student_id)` |
| `audit_log` | append-only: `actor_id`, `action`, `table_name`, `record_id`, `details`, `created_at` |

Notes:
- Legacy 128-D dlib face vectors (in `students.face_embedding`) and 256-D Resemblyzer voice vectors are kept only until the Phase 2 worker migrates them; the pgvector tables hold the 512-D / 192-D Phase 2 vectors.
- Foreign keys from `attendance_logs` and `subject_students` to `students` and `subjects` are needed for the joined selects (e.g. `students(name, student_id)`) to work.

---

## ▶️ Running the App <a id="running-the-app"></a>

For the local UI, REST API and optional ML worker together, copy `.env.example` and
`.streamlit/secrets.toml.example`, fill in local credentials, and provision worker model files as described in `worker/README.md`. Then run:

```bash
docker compose up --build
```

The app opens at **http://localhost:8501**; the full worker's FastAPI docs are at
**http://localhost:8000/docs**. The Railway API profile is lighter and does not include the worker inference routes. To run only the legacy native Streamlit path, unset `DATA_API_URL` before `streamlit run app.py`.

---

## 📖 Usage Guide

### As a Teacher
1. Open the app and choose **Teacher Portal**.
2. Register a new account or sign in.
3. Go to **Manage Subjects** → **Create New Subject**, then use **Share Code** to get the join code, link and QR code.
4. Go to **Take Attendance**, pick a subject, and click **Add Photos** (upload or camera). Then click **Analyze Faces**.
5. Review the report and click **Save and Confirm**.
6. Open **Attendance Records** to browse sessions and fix individual entries if needed.

### As a Student
1. Open the app and choose **Student Portal** (or open your teacher's join link).
2. Use **FaceID Scanner** to sign in. If your face isn't recognised, you'll be offered the registration form (name, USN, PIN). Alternatively sign in with **Student ID & PIN**.
3. Join a class using **Enroll in subject** or the join link / QR code.
4. Check your **Attended** and **Absent** history for each subject.

### Join Link Format
```
https://web-production-6480154d.up.railway.app/?join-code=<CLASS_CODE>
```

---

## 🔒 Privacy & Legal (DPDP / GDPR)

Smart Attendance processes biometric data, so privacy is a feature, not a footnote. Full details: `docs/privacy/privacy-notice.md` (the notice), `docs/privacy/dpia.md` (DPIA + proportionality), `docs/privacy/cancelable-templates.md` (future option, not built). Code: `src/database/privacy.py`, migration `005_phase3_privacy.sql`.

**India DPDP Act 2023** (official text: https://www.indiacode.nic.in/bitstream/123456789/22037/2/a2023-22.pdf — section numbers verified against the Act text, 2026-11-22):

| Requirement | What the app does |
|---|---|
| Plain-language Notice (Sec. 5) | Shown at registration and in "My data & privacy"; versioned (`PRIVACY_NOTICE_VERSION = "1.0"`) |
| Withdrawable Consent (Sec. 6(1), 6(4), 6(6)) | Consent recorded with timestamp + notice version (Sec. 6(10) burden of proof); withdrawal is one click, as easy as giving consent |
| Verifiable parental consent, under 18 (Sec. 9(1)) | Under-18s register PIN-only; a parent/guardian must consent in person to the teacher before any template is made; the gate fails closed on unknown age |
| Security safeguards + breach reporting (Sec. 8(5), 8(6)) | RLS, anon-key-only UI, `audit_log` of every template read. Breach records are kept by hand; the app has no screen for them (see `docs/privacy/dpia.md`) |
| Erasure on withdrawal / purpose end (Sec. 8(7)) | "Delete My Biometric Data" deletes templates from `face_embeddings`/`voice_embeddings` + legacy columns, and logs it |
| Access summary (Sec. 11) | "My data & privacy" shows identity, enrolments, template counts + model versions, consent state, attendance totals — never `pin_hash` or vectors |
| Correction + erasure self-service (Sec. 12) | Correct your name; delete your templates |
| Grievance contact (Sec. 8(9), 8(10) / Sec. 13) | Grievance officer contact in-app + in the notice — **currently a placeholder (`grievance-officer@example.invalid`); Naman must fill in a real contact before deployment** |

**GDPR Art. 9 + AEPD biometric attendance guidelines** (https://gdpr-info.eu/art-9-gdpr/): biometric data is a special category. Consent is only freely given because a **non-biometric fallback** exists — Student ID + PIN login and teacher manual marking, with no penalty and no difference in the record. Every template read/match is logged in `audit_log` (`template_access`, identifiers + counts only). Proportionality and the DPIA are in `docs/privacy/dpia.md`.

**Templates:** raw photos/audio are processed in memory and deleted immediately after inference — never written to disk or object storage (tested). Templates live in separate pgvector tables, away from identity rows, under strict RLS. Encryption at rest is a **Supabase platform setting, not app-level encryption** — the app does not encrypt vectors itself and does not claim to. ISO/IEC 24745 cancelable templates are documented as a future option only (`docs/privacy/cancelable-templates.md`).

**What Phase 3 built (code complete, NOT deployed):** consent + parental-consent flows, access summary, correction, "Delete My Biometric Data", template-access audit logging (UI + worker), transactional subject delete (`delete_subject_tx`), unenrol confirmation, locked dependencies, CI, MIT licence, example secrets, XSRF/CORS on. Migration 005 has **not** been run live yet.

---

## 🐳 Dev Container / Codespaces

The repository ships with a `.devcontainer` configuration (Python 3.11), so you can open it directly in **GitHub Codespaces** or **VS Code Dev Containers** for a ready-to-run environment. The app starts automatically on port 8501.

---

## 🩺 Troubleshooting

| Problem | Solution |
|---|---|
| `dlib` fails to install | Install `cmake` and a C++ build toolchain, or use the prebuilt `dlib-bin` package. |
| `pkg_resources` not found | Already handled by the shim in `app.py`; also make sure `setuptools` is installed. |
| `KeyError: 'SUPABASE_URL'` | Add `SUPABASE_URL` and `SUPABASE_KEY` as top-level keys in `.streamlit/secrets.toml`. |
| Supabase connection errors | Verify the URL / key and the table and column names above. |
| Camera not working | Allow browser permissions and use `localhost` or HTTPS. |
| "Liveness check" on a real face | Keep one full face centered in frame; use even lighting and avoid strong backlight or glare. |
| Faces not recognised | Use good lighting and face the camera; students can also sign in with Student ID + PIN, or ask a teacher to mark attendance manually. |
| Wrong student marked present | Lower the distance threshold (default `0.38`) in `face_pipeline.py` / `teacher_screen.py`, or fix the entry in **Attendance Records**. |

---

## Honest Threat Model and Limitations

This section states plainly what the system does **not** protect against yet. Do not rely on the features below beyond what is written here.

### What is NOT true today
- **Printed photos and video replays are not reliably blocked.** Face login runs MiniFASNet on a single photo. On 24 public webcam clips: 53 of 58 real frames accepted; 34 of 52 monitor frames and 1 of 26 printed-photo frames rejected. Face login is therefore a *convenience* factor, not a security boundary: the Google account decides which student profile can be opened. The worker's extra blink/head-turn challenge is **not deployed and not evaluated** (see below).
- **The face-match threshold (0.38, legacy) is uncalibrated.** It was chosen ad hoc, not measured on a labelled dataset, so the real false-match / false-non-match rates are unknown. The worker's thresholds are uncalibrated starting points too.
- **Biometric templates are stored as plain embedding vectors** in Supabase (512-D face / 192-D voice in pgvector; 128-D / 256-D legacy vectors in `students`). They are not encrypted at rest by the app, and they cannot be revoked like a password if leaked — a new scan is the only rotation. Encryption at rest is a Supabase platform setting, not app-level encryption. Cancelable templates (ISO/IEC 24745) are documented as a future option only.
- **1:N face matching is scoped to the enrolled roster only when the caller passes `candidate_ids`.** The pipeline logs a warning when it is not given; the teacher classroom flow does pass it.

### What is fixed (Phases 0–1, verified)
- **PINs are hashed with Argon2id** (OWASP Password Storage Cheat Sheet); legacy bcrypt hashes are transparently re-hashed on the next successful login. PIN and password sign-in is limited per Google account (5 failures in 24 hours, then a lockout that doubles), and fails closed on PIN-less accounts. Face sign-in locks after 3 failures, and a successful face sign-in resets its count.
- **Row Level Security is implemented** in the migration set: student and teacher reads are scoped to the signed-in user, and the API forwards that user's JWT to Postgres. The service-role key is restricted to the private API environment and must never be placed in Streamlit code. Confirm the live database has the required migrations applied.
- **1:1-only face login:** student face login verifies against the claimed student's template only.
- **Google OIDC sign-in** is configured for the Railway web service; the Streamlit session supplies the Supabase JWT used for RLS-protected API requests.

### Remaining biometric work
- **Real presentation-attack detection (PAD):** the live app runs MiniFASNet on one photo. Stopping printed photos needs more than that (for example a blink or head-turn challenge), evaluated per ISO/IEC 30107-3 (APCER/BPCER).
- **Calibrated matching:** measure FMR/FNMR curves and set the operating threshold per ISO/IEC 19795-1 instead of the ad-hoc 0.38.
- **Template protection:** evaluate encrypted / cancellable template storage before any production deployment holding real student biometrics.

### Safe operation until then
Use this system for low-stakes classroom attendance with a teacher present, keep the teacher's review-before-saving step enabled, and correct entries from **Attendance Records** when the AI is wrong. Do not use face-only login as the sole gate for anything high-stakes (exams, payments, access control).

### Optional ML worker code (not in current Railway profile)
- **Separate ML worker** (`worker/`, `Dockerfile.worker`, `docker-compose.yml`): FastAPI service with `POST /jobs`, `GET /jobs/{id}`, `GET /healthz`, and `GET /readyz`; PostgreSQL `FOR UPDATE SKIP LOCKED` queue (`inference_jobs`). The Railway data API uses `Dockerfile.api` and does not expose ML job endpoints.
- **ONNX face pipeline** (`worker/face_onnx.py`): SCRFD detection + 5-point alignment, overlapping tiled inference + NMS for back-row faces, ArcFace/AdaFace batched embeddings, AdaFace/MagFace feature-norm quality gate, Hungarian one-to-one matching + second-best margin test. The legacy dlib path is kept behind the explicit `FACE_BACKEND=dlib` flag; the ONNX path is the default and fails loudly when weights are missing.
- **Face PAD** (`worker/pad.py`): MiniFASNet/CDCN passive PAD plus a randomised blink/head-turn active challenge. The heuristic liveness is removed as a gate; if the PAD model is unavailable the check **rejects** (fail closed).
- **Voice** (`worker/voice_onnx.py`): ECAPA-TDNN + pyannote diarization + AASIST anti-spoofing + server-issued random challenge phrase. No speech-recognition check of the phrase (needs Naman's approval first).
- **Evaluation** (`scripts/evaluate_biometrics.py`): ISO/IEC 19795-1 (ROC/DET, FMR/FNMR, EER, FPIR/FNIR, FTE/FTA) and ISO/IEC 30107-3 (APCER/BPCER/IAPMR) from a labelled dataset — **no labelled classroom set exists yet, so no thresholds have been calibrated and no metrics have been measured**. All worker thresholds are uncalibrated starting points.
- **Load test** (`tests/load/locustfile.py`): scenarios for logins, attendance lookups, and group-photo jobs, with p50/p95/p99 and error-rate reporting. **No benchmark has been run**; the ML worker is not deployed and model weights are absent.

**Worker deployment prerequisites:** model weights are not bundled and must be supplied to the worker image; Hugging Face access may be required for its model caches; the worker is not part of the current Railway profile. The status of database migrations must be checked in the connected Supabase project. Until the worker is deployed and evaluated on consented classroom data, the biometric limitations above still apply.

### Privacy and engineering controls in the repository
- **Privacy, DPDP Act 2023 + GDPR Art. 9** (see [Privacy](#-privacy--legal-dpdp--gdpr) and `docs/privacy/`): plain-language notice (Sec. 5), versioned consent records with withdrawal (Sec. 6(1), 6(4)), verifiable parental consent for under-18s with a fail-closed gate (Sec. 9(1)), erasure on withdrawal/purpose end (Sec. 8(7)), access summary (Sec. 11), correction + "Delete My Biometric Data" self-service (Sec. 12), grievance contact — **currently a placeholder, must be filled in before deployment** (Sec. 8(9), 8(10) / Sec. 13).
- **Non-biometric fallback:** PIN login + teacher manual marking, stated in the UI as working with no penalty, so biometric consent is genuinely free.
- **Template-access audit logging:** every load of class templates for a photo scan (migration 020) and every `match_faces` call is written to `audit_log` with identifiers + counts only — never vectors, photos or audio.
- **Engineering:** locked dependencies (`requirements-ui.lock`, `worker/requirements.lock`, Python 3.11), GitHub Actions CI (ruff, mypy, bandit, pip-audit, pytest), MIT `LICENSE`, `.streamlit/secrets.toml.example` + `.env.example` (placeholders only), XSRF/CORS protection on (dev container fixed, audit 44), confirmation dialog for unenrol, transactional subject delete (`delete_subject_tx`, migration 005).
- **Operational follow-up:** verify migrations in the live Supabase project; replace the grievance contact placeholder; complete the legacy date-of-birth backfill used by the under-18 gate; and review retention and deletion operations. Templates remain plain vectors without app-level encryption or cancelable-template rotation, and worker PAD/anti-spoofing remains unevaluated.

---

## 🔮 Future Improvements

- SMS notifications for low attendance (needs phone numbers, consent and a paid provider)

---

## 🤝 Contributing

Contributions are welcome!

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/your-feature`
3. Commit your changes: `git commit -m "Add your feature"`
4. Push to the branch: `git push origin feature/your-feature`
5. Open a Pull Request

---

## 📄 License

MIT — see the [`LICENSE`](LICENSE) file.

---

## 👤 Author

**Naman** – [@namankrag](https://github.com/namankrag)
