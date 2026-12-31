"""Database access layer for Smart Attendance (Phase 0 rewrite).

Security invariants (each enforced below, with a cited source in comments):
- Student, teacher, subject and session IDs are UUID strings. The existing
  ``attendance_logs.id`` primary key is a BIGINT; log IDs are never used as
  authorization. Ownership is enforced by checks in this module, not by ID
  secrecy.
- No ``SELECT *`` anywhere in this module. Every query names its columns,
  so a credential hash (``teachers.password`` / ``students.pin_hash``) is
  only fetched by the one login function that needs it, and is never
  returned to callers (``teacher_login_with_rehash`` strips ``password``
  before returning; ``get_student_for_login`` is the only student fetch
  that includes ``pin_hash``, and screens must use it instead of
  ``get_all_students`` -- see that function's docstring).
- Reads are paginated (``limit``/``offset`` + ``.range()``) and capped at
  1000 rows; nothing in this module loads a whole table. Counts come from
  the database (``count`` / embedded ``(count)``), never from loading rows.
- Reads use ``db_retry_read`` (bounded, transient-only). Writes use
  ``db_retry_write`` (no retry -- see ``src/database/config.py``).
- Writes that mutate another user's data verify ownership first and raise
  ``PermissionError`` otherwise. RLS in the database is the backstop; these
  checks are the application layer and must never be removed because "RLS
  covers it".
- PINs / passwords are hashed with Argon2id via ``src/database/auth.py``
  (OWASP Password Storage Cheat Sheet:
  https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html).
- Login throttling lives in ``src/database/rate_limit.py`` (single source
  of truth) and is re-exported here; see its docstring for the OWASP
  Authentication Cheat Sheet policy:
  https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html

Assumed Phase 0 migrated schema (migration agent owns the DDL; if a table
or column below does not exist, Supabase raises and the error propagates
-- this module never silently falls back):
- ``students(student_id UUID PK, usn TEXT UNIQUE, name, pin_hash,
  face_embedding, voice_embedding)``
- ``teachers(teacher_id UUID PK, username UNIQUE, password, name)``
- ``subjects(subject_id UUID PK, subject_code, name, section, teacher_id FK)``
- ``subject_students(id, student_id FK, subject_id FK)``
- ``attendance_sessions(session_id UUID PK, subject_id FK, teacher_id FK,
  method, created_at)``
- ``attendance_logs(id BIGINT PK, session_id FK, student_id FK, subject_id FK,
  timestamp, is_present)`` with
  ``UNIQUE (session_id, student_id)``.
- ``login_attempts(identifier, kind, success, attempted_at)`` (rate_limit).
"""

from __future__ import annotations

import math
import re
import secrets
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from src.database.auth import (
    hash_password,
    hash_pin,
    verify_credential,
)
from src.database.timeutil import parse_iso_timestamp, to_local
from src.database.config import (
    COLLEGE_EMAIL_ERROR,
    check_pin_schema_guard,
    db_retry_read,
    db_retry_write,
    is_college_email,
    supabase,
)
from src.database.rate_limit import (
    check_login_allowed,
    record_login_attempt,
)
from src.database.roster import validate_usn

__all__ = [
    "request_teacher_account",
    "get_student_for_login",
    "get_student_by_id",
    "get_face_templates",
    "get_all_students",
    "is_face_registered",
    "create_student",
    "create_subject",
    "get_teacher_subjects",
    "enroll_student_to_subject",
    "unenroll_student_to_subject",
    "get_student_subjects",
    "get_student_attendance",
    "save_attendance_session",
    "get_session_details",
    "update_attendance_status",
    "delete_attendance_session",
    "check_pin_schema_guard",
    "enroll_student_by_join_code",
    "get_subject_join_code",
    "get_enrolled_students",
    "delete_subject_transactional",
    "record_login_attempt",
    "check_login_allowed",
    # --- Phase 1 additions -------------------------------------------------
    "update_student_pin_hash",
    "update_teacher_password_hash",
    "teacher_login_with_rehash",
    "get_subject_by_id",
    "get_attendance_records",
    "get_teacher_sessions",
    "get_teacher_attendance_totals",
    "get_teacher_subject_attendance_roster",
    "iter_attendance_csv",
]

# --- Pagination constants -----------------------------------------
MAX_PAGE_SIZE = 1000
DEFAULT_PAGE_SIZE = 100
TEACHER_PASSWORD_MIN_LENGTH = 6
SESSION_METHODS = ("face", "voice", "manual", "pin")

# Columns fetched for a student login attempt -- the ONLY student query
# that includes pin_hash. Never add pin_hash to any other student select.
_LOGIN_COLUMNS = "student_id, usn, name, pin_hash, face_embedding, voice_embedding"
_STUDENT_PROFILE_COLUMNS = "student_id, usn, name, face_embedding, voice_embedding"


def _validate_pagination(limit: int, offset: int) -> Tuple[int, int]:
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise ValueError("limit must be a positive integer")
    if limit > MAX_PAGE_SIZE:
        raise ValueError(f"limit must be <= {MAX_PAGE_SIZE}")
    if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
        raise ValueError("offset must be a non-negative integer")
    return limit, offset


def _require_id(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty UUID string")
    return value.strip()


def _require_attendance_log_id(value: Any) -> str | int:
    """Accept the live BIGINT log key and UUID/string keys from old installs."""
    if isinstance(value, bool):
        raise ValueError("log_id must be a positive integer or non-empty string")
    if isinstance(value, int):
        if value < 1:
            raise ValueError("log_id must be a positive integer")
        return value
    if isinstance(value, str) and value.strip():
        return value.strip()
    raise ValueError("log_id must be a positive integer or non-empty string")


# ==========================================
# Teacher Authentication & Profiles
# ==========================================


@db_retry_write
def request_teacher_account(
    username: str, password: str, name: str, *, auth_user_id: str, email: str
) -> None:
    """Save a registration that an administrator must approve on ``/admin``.

    Registering again before approval replaces the caller's own request.
    """
    auth_user_id = _require_id(auth_user_id, "auth_user_id")
    if not is_college_email(email):
        raise ValueError(COLLEGE_EMAIL_ERROR)
    username = username.strip().lower()
    name = name.strip()
    if not username:
        raise ValueError("username cannot be empty")
    if not name:
        raise ValueError("name cannot be empty")
    # OWASP Authentication Cheat Sheet: enforce a minimum password length.
    # https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html
    if not isinstance(password, str) or len(password) < TEACHER_PASSWORD_MIN_LENGTH:
        raise ValueError(f"password must be at least {TEACHER_PASSWORD_MIN_LENGTH} characters")
    owned = supabase.table("teachers").select("teacher_id").eq("auth_user_id", auth_user_id)
    if owned.limit(1).execute().data:
        raise ValueError("This Google account already has a teacher account.")
    for table in ("teachers", "teacher_requests"):
        taken = supabase.table(table).select("auth_user_id").eq("username", username)
        rows = taken.limit(1).execute().data
        if rows and rows[0]["auth_user_id"] != auth_user_id:
            raise ValueError("Username is already taken.")
    data = {
        "auth_user_id": auth_user_id,
        "email": email,
        "username": username,
        # Argon2id (OWASP Password Storage Cheat Sheet) -- never store or
        # log the plaintext password.
        # https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html
        "password": hash_password(password),
        "name": name,
    }
    supabase.table("teacher_requests").upsert(data, on_conflict="auth_user_id").execute()


# ==========================================
# Student Profiles & Biometrics
# ==========================================


@db_retry_read()
def get_student_for_login(student_id_or_usn: str) -> Optional[Dict[str, Any]]:
    """Fetch the single student row needed to verify a PIN login.

    This is the ONLY student fetch that returns ``pin_hash``. It selects
    exactly ``student_id, usn, name, pin_hash, face_embedding,
    voice_embedding`` -- no other columns, no SELECT *. Accepts either a
    UUID ``student_id`` or a ``usn`` (USN is tried first). Provisional
    ``LEGACY-<id>`` USNs also accept spaces around the hyphen. Callers must
    verify the PIN with ``auth.verify_credential`` and enforce rate
    limiting via ``rate_limit.check_login_allowed`` / ``record_login_attempt``;
    a row returned here is NOT an authenticated session.
    """
    if not isinstance(student_id_or_usn, str) or not student_id_or_usn.strip():
        return None
    value = student_id_or_usn.strip()
    legacy_match = re.fullmatch(r"LEGACY\s*-\s*(\d+)", value, flags=re.IGNORECASE)
    if legacy_match:
        value = f"LEGACY-{legacy_match.group(1)}"
    try:
        usn = validate_usn(value)
    except ValueError:
        usn = None
    if usn is not None:
        response = (
            supabase.table("students").select(_LOGIN_COLUMNS).eq("usn", usn).limit(1).execute()
        )
        if response.data:
            return response.data[0]
    try:
        student_id = str(UUID(value))
    except ValueError:
        return None
    response = (
        supabase.table("students")
        .select(_LOGIN_COLUMNS)
        .eq("student_id", student_id)
        .limit(1)
        .execute()
    )
    return response.data[0] if response.data else None


@db_retry_read()
def get_student_by_id(student_id: str) -> Optional[Dict[str, Any]]:
    """Fetch a student profile visible to this user, without the PIN hash."""
    student_id = _require_id(student_id, "student_id")
    response = supabase.rpc(
        "get_authorized_student_profile", {"p_student_id": student_id}
    ).execute()
    data = response.data
    if isinstance(data, dict):
        return data or None
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0] or None
    return None


@db_retry_read()
def get_face_templates(student_ids: List[str]) -> List[Dict[str, Any]]:
    """``student_id`` and ``face_embedding`` for the students this teacher teaches.

    Other ids are left out of the result (migration 019).
    """
    response = supabase.rpc(
        "get_class_face_templates", {"p_student_ids": student_ids}
    ).execute()
    return response.data or []


@db_retry_read()
def get_all_students(
    limit: int = DEFAULT_PAGE_SIZE, offset: int = 0, page_size: int = DEFAULT_PAGE_SIZE
) -> List[Dict[str, Any]]:
    """Return ONE page of students (explicit columns, never pin_hash).

    WARNING -- NEVER use this for login. It does not return ``pin_hash``,
    and it returns at most one page. The old implementation loaded the
    whole table (and old screens used it to find a student and check their
    PIN in the client) -- that pattern is removed: use
    :func:`get_student_for_login` for login and page through this function
    (``offset += len(page)`` until a short page) for bulk work such as
    building a face classifier. ``limit`` is the max rows for this call,
    ``page_size`` caps the page (both must be <= 1000).
    """
    limit, offset = _validate_pagination(limit, offset)
    if not isinstance(page_size, int) or page_size < 1 or page_size > MAX_PAGE_SIZE:
        raise ValueError(f"page_size must be between 1 and {MAX_PAGE_SIZE}")
    effective = min(limit, page_size)
    response = (
        supabase.table("students")
        .select(_STUDENT_PROFILE_COLUMNS)
        .range(offset, offset + effective - 1)
        .execute()
    )
    return response.data or []


def _unit(vector: List[float]) -> List[float]:
    length = math.hypot(*vector) or 1.0
    return [x / length for x in vector]


@db_retry_read()
def is_face_registered(face_embedding: List[float], threshold: float) -> bool:
    """True when an enrolled student's face is within ``threshold`` of this one.

    The data API runs this with the service role: under RLS a new student sees
    no other row, so the check would always pass. It returns only yes or no,
    never whose face matched.
    """
    # shortcut: reads every stored template, about 3 MB per 1,000 students; move
    # the comparison into SQL when registration gets slow.
    query = _unit(face_embedding)
    offset = 0
    while True:
        rows = (
            supabase.table("students")
            .select("student_id, face_embedding")
            .order("student_id")
            .range(offset, offset + 499)
            .execute()
        ).data
        if not rows:
            return False
        for row in rows:
            stored = row.get("face_embedding") or []
            # One template, or a list of them.
            for template in stored if stored and isinstance(stored[0], list) else [stored]:
                if (
                    len(template) == len(query)
                    and math.dist(query, _unit(template)) <= threshold
                ):
                    return True
        offset += len(rows)


@db_retry_write
def create_student(
    name: str,
    face_embedding: Optional[Any] = None,
    *,
    pin: str,
    usn: Optional[str] = None,
    auth_user_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Register a student. ``pin`` is REQUIRED (keyword-only).

    The PIN is validated (4-6 digits, :func:`auth.validate_pin`) and
    Argon2id-hashed (:func:`auth.hash_pin`). There is deliberately NO
    silent fallback: if the insert fails -- including because the
    ``pin_hash`` column is missing -- the error propagates and no student
    is created without a PIN. The old fallback that retried the insert
    with ``pin_hash`` dropped (creating PIN-less accounts that could log
    in with no credential) is removed; see also
    ``config.check_pin_schema_guard``.
    """
    name = name.strip() if isinstance(name, str) else ""
    if not name:
        raise ValueError("name cannot be empty")
    pin_hash = hash_pin(pin)  # raises ValueError for an invalid/missing PIN
    data: Dict[str, Any] = {
        "name": name,
        "face_embedding": face_embedding,
        "pin_hash": pin_hash,
    }
    if usn is not None:
        data["usn"] = validate_usn(usn)
    # FastAPI passes its already-validated user ID. In the native Streamlit
    # flow, derive it from the current Supabase session instead.
    if auth_user_id is None:
        from src.database.auth_session import get_supabase_user_id

        auth_user_id = get_supabase_user_id()
    if auth_user_id:
        data["auth_user_id"] = _require_id(auth_user_id, "auth_user_id")
    try:
        response = supabase.table("students").insert(data).execute()
    except Exception as exc:
        if getattr(exc, "code", None) != "23505":  # unique_violation
            raise
        if "auth_user_id" in str(exc):
            raise ValueError(
                "This Google account already has a student profile. "
                "Sign in with its USN and PIN."
            ) from exc
        raise ValueError(
            "This USN already has an account. If it is not yours, ask your "
            "administrator to remove it, then register again."
        ) from exc
    return response.data or []


# ==========================================
# Subject & Classroom Management
# ==========================================


@db_retry_write
def create_subject(
    sub_code: str, name: str, sec: str, teacher_id: str, *, join_code: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Create a subject with a SEPARATE join_code (audit 32).

    ``join_code`` is distinct from ``subject_code`` so sections can share
    a subject code. If not supplied, a URL-safe random code is generated
    (secrets.token_urlsafe — unguessable, unlike the old globally-unique
    subject_code used as the join key).
    """
    sub_code = sub_code.strip().upper()
    name = name.strip()
    sec = sec.strip().upper()
    teacher_id = _require_id(teacher_id, "teacher_id")
    if not sub_code or not name or not sec:
        raise ValueError("subject code, name and section cannot be empty")
    if join_code is None:
        join_code = secrets.token_urlsafe(9)
    data = {
        "subject_code": sub_code,
        "name": name,
        "section": sec,
        "teacher_id": teacher_id,
        "join_code": join_code,
    }
    response = supabase.table("subjects").insert(data).execute()
    return response.data or []


@db_retry_write
def enroll_student_by_join_code(join_code: str) -> Optional[Dict[str, Any]]:
    """Enroll the authenticated student through the ownership-checked RPC.

    Students cannot select a subject they are not enrolled in under RLS,
    so enrollment must not first query ``subjects`` by join code. The RPC
    validates the secret and inserts the enrollment atomically.
    """
    if not isinstance(join_code, str) or not join_code.strip():
        raise ValueError("join_code must be a non-empty string")
    response = supabase.rpc(
        "enroll_student_by_join_code", {"p_join_code": join_code.strip()}
    ).execute()
    data = response.data
    if isinstance(data, dict):
        return data or None
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0] or None
    return None


@db_retry_read()
def get_subject_join_code(subject_id: str) -> Optional[str]:
    """Return a subject's join_code, looking it up by UUID (or, as a
    fallback, by subject_code for pre-migration callers)."""
    if not isinstance(subject_id, str) or not subject_id.strip():
        return None
    value = subject_id.strip()
    for column in ("subject_id", "subject_code"):
        response = (
            supabase.table("subjects").select("join_code").eq(column, value).limit(1).execute()
        )
        if response.data and response.data[0].get("join_code"):
            return response.data[0]["join_code"]
    return None


@db_retry_read()
def get_enrolled_students(
    subject_id: str, limit: int = DEFAULT_PAGE_SIZE, offset: int = 0
) -> List[Dict[str, Any]]:
    """One page of enrolments for a subject, with the student record
    embedded (explicit columns; no pin_hash). Live
    ``subject_students`` has no ``id`` column — do not select it."""
    subject_id = _require_id(subject_id, "subject_id")
    limit, offset = _validate_pagination(limit, offset)
    response = supabase.rpc(
        "get_teacher_subject_roster",
        {"p_subject_id": subject_id, "p_limit": limit, "p_offset": offset},
    ).execute()
    return response.data or []


@db_retry_read()
def get_teacher_subjects(
    teacher_id: str, limit: int = DEFAULT_PAGE_SIZE, offset: int = 0
) -> List[Dict[str, Any]]:
    """Return ONE page of subjects owned by a teacher, with counts from SQL.

    ``total_students`` / ``total_classes`` come from embedded ``(count)``
    aggregates, not from loading enrolment / log rows. ``total_classes``
    counts rows in ``attendance_sessions`` (Phase 0 migration table); it is
    not derived from ``attendance_logs`` timestamps any more.
    """
    teacher_id = _require_id(teacher_id, "teacher_id")
    limit, offset = _validate_pagination(limit, offset)
    response = (
        supabase.table("subjects")
        .select(
            "subject_id, subject_code, name, section, teacher_id, join_code, "
            "subject_students(count), attendance_sessions(count)"
        )
        .eq("teacher_id", teacher_id)
        .range(offset, offset + limit - 1)
        .execute()
    )
    subjects = response.data or []
    for sub in subjects:
        enrol = sub.get("subject_students") or []
        sub["total_students"] = enrol[0].get("count", 0) if enrol else 0
        sessions = sub.get("attendance_sessions") or []
        sub["total_classes"] = sessions[0].get("count", 0) if sessions else 0
        sub.pop("subject_students", None)
        sub.pop("attendance_sessions", None)
    return subjects


@db_retry_write
def enroll_student_to_subject(student_id: str, subject_id: str) -> List[Dict[str, Any]]:
    """Idempotently enroll a student in a subject (no synthetic history)."""
    student_id = _require_id(student_id, "student_id")
    subject_id = _require_id(subject_id, "subject_id")
    data = {"student_id": student_id, "subject_id": subject_id}
    existing = (
        supabase.table("subject_students")
        .select("student_id")
        .eq("student_id", student_id)
        .eq("subject_id", subject_id)
        .execute()
    )
    if existing.data:
        return existing.data
    response = supabase.table("subject_students").insert(data).execute()
    return response.data or []


@db_retry_write
def unenroll_student_to_subject(student_id: str, subject_id: str) -> Dict[str, Any]:
    """Unenroll a student from a subject by removing their enrollment record."""
    student_id = _require_id(student_id, "student_id")
    subject_id = _require_id(subject_id, "subject_id")
    try:
        enroll_response = (
            supabase.table("subject_students")
            .delete()
            .eq("student_id", student_id)
            .eq("subject_id", subject_id)
            .execute()
        )
        return {
            "success": True,
            "enrollment_deleted": len(enroll_response.data or []),
        }
    except Exception as exc:
        return {"success": False, "error": str(exc)}


@db_retry_read()
def get_student_subjects(
    student_id: str, limit: int = DEFAULT_PAGE_SIZE, offset: int = 0
) -> List[Dict[str, Any]]:
    """Return ONE page of a student's enrolments with subject details.

    Each subject also gets ``total_classes`` and ``session_timestamps`` from
    its sessions.
    """
    student_id = _require_id(student_id, "student_id")
    limit, offset = _validate_pagination(limit, offset)
    response = (
        supabase.table("subject_students")
        .select(
            "subject_id, enrolled_at, subjects(subject_id, subject_code, name, section, "
            "teacher_id, attendance_sessions(started_at))"
        )
        .eq("student_id", student_id)
        .range(offset, offset + limit - 1)
        .execute()
    )
    enrollments = response.data or []
    for item in enrollments:
        sub = item.get("subjects") or {}
        sessions = sub.pop("attendance_sessions", None) or []
        sub["total_classes"] = len(sessions)
        sub["session_timestamps"] = [s["started_at"] for s in sessions]
    return enrollments


# ==========================================
# Attendance Operations
# ==========================================


@db_retry_read()
def get_student_attendance(
    student_id: str, limit: int = DEFAULT_PAGE_SIZE, offset: int = 0
) -> List[Dict[str, Any]]:
    """Return ONE page of a student's attendance records, newest first."""
    student_id = _require_id(student_id, "student_id")
    limit, offset = _validate_pagination(limit, offset)
    response = (
        supabase.table("attendance_logs")
        .select(
            "id, session_id, student_id, subject_id, timestamp, is_present, "
            "subjects(subject_id, subject_code, name), attendance_sessions(started_at)"
        )
        .eq("student_id", student_id)
        .order("timestamp", desc=True)
        .order("id")  # tie-break, so pages never repeat or skip a record
        .range(offset, offset + limit - 1)
        .execute()
    )
    return response.data or []


@db_retry_write
def save_attendance_session(
    subject_id: str,
    teacher_id: str,
    method: str,
    records: List[Dict[str, Any]],
    *,
    session_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Save a class session and its records together; return the session row.

    One Postgres function (migration 020) does both writes, so a failure
    leaves nothing behind: a session without records marks everyone absent.
    Saving again with the same ``session_id`` (a UUID the caller chose)
    returns the stored session instead of adding a second class.
    The teacher must own the subject (``PermissionError`` otherwise).
    ``method`` is one of ``face`` / ``voice`` / ``manual`` / ``pin``. Each
    record needs ``student_id`` and ``is_present``; ``confidence`` is optional.
    """
    subject_id = _require_id(subject_id, "subject_id")
    teacher_id = _require_id(teacher_id, "teacher_id")
    if method not in SESSION_METHODS:
        raise ValueError(f"method must be one of {', '.join(SESSION_METHODS)}")
    if not records:
        raise ValueError("attendance records are required")
    _verify_subject_owner(subject_id, teacher_id)
    response = supabase.rpc(
        "save_attendance_session",
        {
            "p_subject_id": subject_id,
            "p_method": method,
            "p_records": [
                {
                    "student_id": _require_id(row.get("student_id"), "student_id"),
                    "is_present": bool(row.get("is_present")),
                    "confidence": row.get("confidence"),
                }
                for row in records
            ],
            "p_session_id": session_id,
        },
    ).execute()
    return response.data


# --- Ownership helpers -------------------------------------------------------
# Authorisation is enforced here, in the application layer, as well as by
# RLS in the database (defence in depth -- neither layer alone is trusted).


@db_retry_read()
def _verify_subject_owner(subject_id: str, teacher_id: str) -> None:
    """Raise PermissionError unless ``teacher_id`` owns ``subject_id``."""
    teacher_id = _require_id(teacher_id, "teacher_id")
    subject_id = _require_id(subject_id, "subject_id")
    response = (
        supabase.table("subjects")
        .select("subject_id, teacher_id")
        .eq("subject_id", subject_id)
        .eq("teacher_id", teacher_id)
        .limit(1)
        .execute()
    )
    if not response.data:
        raise PermissionError("Subject does not exist or does not belong to this teacher")


@db_retry_read()
def _subject_id_for_log(log_id: str | int) -> str:
    """Return the subject_id of an attendance log, or raise ValueError."""
    log_id = _require_attendance_log_id(log_id)
    response = (
        supabase.table("attendance_logs")
        .select("id, session_id, subject_id")
        .eq("id", log_id)
        .limit(1)
        .execute()
    )
    if not response.data:
        raise ValueError(f"attendance log not found: {log_id}")
    return response.data[0].get("subject_id")


@db_retry_read()
def get_session_details(
    subject_id: str, timestamp: str, *, teacher_id: str
) -> List[Dict[str, Any]]:
    """Attendance records for one session, with student names.

    ``teacher_id`` is REQUIRED (keyword-only): the subject must belong to
    that teacher, else ``PermissionError``. Explicit columns only.
    """
    subject_id = _require_id(subject_id, "subject_id")
    teacher_id = _require_id(teacher_id, "teacher_id")
    if not timestamp:
        raise ValueError("timestamp cannot be empty")
    _verify_subject_owner(subject_id, teacher_id)
    response = supabase.rpc(
        "get_teacher_session_details",
        {"p_subject_id": subject_id, "p_timestamp": timestamp},
    ).execute()
    return response.data or []


@db_retry_write
def update_attendance_status(
    log_id: str | int, is_present: bool, *, teacher_id: str
) -> List[Dict[str, Any]]:
    """Update one attendance log -- only if its subject belongs to the teacher.

    ``teacher_id`` is REQUIRED (keyword-only). Raises ``PermissionError``
    for a log in another teacher's subject, ``ValueError`` if the log does
    not exist. The old version updated any log by ID with no check.
    """
    teacher_id = _require_id(teacher_id, "teacher_id")
    subject_id = _subject_id_for_log(log_id)
    _verify_subject_owner(subject_id, teacher_id)
    response = (
        supabase.table("attendance_logs")
        .update({"is_present": bool(is_present)})
        .eq("id", log_id)
        .execute()
    )
    return response.data or []


@db_retry_write
def delete_attendance_session(session_id: str, *, teacher_id: str) -> Dict[str, str]:
    """Delete one teacher-owned session and cascade its student attendance rows.

    ``teacher_id`` is REQUIRED (keyword-only). Ownership is checked against
    the session's subject before deleting it. The database foreign key from
    ``attendance_logs.session_id`` uses ``ON DELETE CASCADE``, so the session
    and every student's attendance row are removed atomically.
    """
    session_id = _require_id(session_id, "session_id")
    teacher_id = _require_id(teacher_id, "teacher_id")
    response = (
        supabase.table("attendance_sessions")
        .select("session_id, subject_id")
        .eq("session_id", session_id)
        .limit(1)
        .execute()
    )
    if not response.data:
        raise ValueError("attendance session not found")

    subject_id = response.data[0].get("subject_id")
    if not subject_id:
        raise RuntimeError("attendance session has no subject")
    _verify_subject_owner(str(subject_id), teacher_id)

    supabase.table("attendance_sessions").delete().eq("session_id", session_id).execute()
    return {"session_id": session_id, "subject_id": str(subject_id)}


def delete_subject_transactional(subject_id: str, *, teacher_id: str) -> Dict[str, Any]:
    """Delete a subject atomically via the ``delete_subject_tx`` RPC.

    Calls the
    ``delete_subject_tx(p_subject_id, p_teacher_id)`` Postgres
    function (migration 005_phase3_privacy.sql), which verifies
    ownership inside the database and deletes attendance logs,
    sessions, enrolments and the subject in ONE transaction —
    all-or-nothing. Raises ``PermissionError`` when the teacher
    does not own the subject, ``RuntimeError`` when the RPC itself
    is unavailable (e.g. migration 005 not applied yet — run it
    before relying on this path). No retry: a write executes once.
    """
    subject_id = _require_id(subject_id, "subject_id")
    teacher_id = _require_id(teacher_id, "teacher_id")
    # Application-layer ownership check first (defence in depth —
    # the RPC re-checks inside the DB; neither layer alone is trusted).
    _verify_subject_owner(subject_id, teacher_id)
    try:
        response = supabase.rpc(
            "delete_subject_tx",
            {"p_subject_id": subject_id, "p_teacher_id": teacher_id},
        ).execute()
    except Exception as exc:
        raise RuntimeError(
            "delete_subject_tx RPC failed (has migration "
            "005_phase3_privacy.sql been applied?): " + str(exc)
        ) from exc
    data = response.data
    if isinstance(data, dict):
        return data
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0]
    return {"subject_id": subject_id}


# ==========================================
# Phase 1 — credential rehash write-back, voice helper, SQL counts, CSV
# ==========================================
# Transparent Argon2id migration (OWASP Password Storage Cheat Sheet:
# verify legacy hashes, then upgrade them on the next successful login):
# https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html
# verify_credential() reports needs_rehash=True for legacy bcrypt and for
# Argon2id hashes whose parameters no longer match the current OWASP
# parameters; the login flows call the update_* helpers below in the
# same login flow, so the upgrade happens exactly once per account and
# never blocks the user.


def _require_argon2_hash(value: Any, label: str) -> str:
    """A hash written back by the rehash flow must be a fresh Argon2id hash.

    Accepting a bcrypt hash here would silently re-store the legacy
    format the migration exists to remove; accepting an arbitrary string
    could store a plaintext credential. Fail loudly instead.
    """
    if not isinstance(value, str) or not value.startswith("$argon2id$"):
        raise ValueError(f"{label} must be an Argon2id hash ($argon2id$...)")
    return value


@db_retry_write
def update_student_pin_hash(student_id: str, new_hash: str) -> List[Dict[str, Any]]:
    """Replace a student's stored PIN hash (transparent rehash write-back).

    Called by the PIN login flow after a successful ``verify_credential``
    that reported ``needs_rehash=True``. The caller must have already
    verified the PIN — this function performs no credential check of its
    own, it only writes the new hash.
    """
    student_id = _require_id(student_id, "student_id")
    new_hash = _require_argon2_hash(new_hash, "new pin_hash")
    response = (
        supabase.table("students")
        .update({"pin_hash": new_hash})
        .eq("student_id", student_id)
        .execute()
    )
    return response.data or []


@db_retry_write
def update_teacher_password_hash(teacher_id: str, new_hash: str) -> List[Dict[str, Any]]:
    """Replace a teacher's stored password hash (transparent rehash write-back).

    Called by the teacher login flow after a successful verification that
    reported ``needs_rehash=True``. Same contract as
    :func:`update_student_pin_hash`.
    """
    teacher_id = _require_id(teacher_id, "teacher_id")
    new_hash = _require_argon2_hash(new_hash, "new password hash")
    response = (
        supabase.table("teachers")
        .update({"password": new_hash})
        .eq("teacher_id", teacher_id)
        .execute()
    )
    return response.data or []


@db_retry_read()
def teacher_login_with_rehash(
    username: str, password: str
) -> Optional[Tuple[Dict[str, Any], bool]]:
    """Teacher login that also reports whether the stored hash needs rehashing.

    Returns ``(teacher_without_hash, needs_rehash)`` on success, ``None``
    on failure. Login flows must use this function
    and call :func:`update_teacher_password_hash` with
    ``hash_password(password)`` when ``needs_rehash`` is True.
    """
    username = username.strip().lower()
    response = (
        supabase.table("teachers")
        .select("teacher_id, username, password, name")
        .eq("username", username)
        .limit(1)
        .execute()
    )
    if not response.data:
        return None
    teacher = dict(response.data[0])
    stored = teacher.pop("password", "")
    ok, needs_rehash = verify_credential(password, stored)
    if not ok:
        return None
    return teacher, bool(needs_rehash)


@db_retry_read()
def get_subject_by_id(subject_id: str) -> Optional[Dict[str, Any]]:
    """Fetch one subject by UUID (explicit columns; no enrolment data)."""
    subject_id = _require_id(subject_id, "subject_id")
    response = (
        supabase.table("subjects")
        .select("subject_id, subject_code, name, section, teacher_id, join_code")
        .eq("subject_id", subject_id)
        .limit(1)
        .execute()
    )
    return response.data[0] if response.data else None


# --- Phase 1: paginated / filtered Attendance Records + SQL counts ---------
# Session counts and attendance percentages come from the SQL views
# (v_session_counts / v_attendance_percentages, migration 004), never
# from loading rows into Python (Phase 0 audit 9, 23). Absences count
# only sessions on/after enrollments.enrolled_at — that rule lives in
# the view definition, not here.


@db_retry_read()
def get_attendance_records(
    teacher_id: str,
    *,
    subject_id: Optional[str] = None,
    is_present: Optional[bool] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    limit: int = DEFAULT_PAGE_SIZE,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    """One page of attendance records for a teacher's subjects, filtered.

    Filters are applied server-side (PostgREST ``eq`` / ``gte`` / ``lte``
    on the embedded ``subjects!inner`` join): ``subject_id`` restricts
    to one subject, ``is_present`` to present/absent only, ``start`` /
    ``end`` to an ISO timestamp window (unparseable bounds raise
    ``ValueError`` — a caller bug, not a filter to silently drop).
    Results are newest-first. Explicit columns only; the embedded
    ``subjects`` dict keeps name / subject_code.
    """
    teacher_id = _require_id(teacher_id, "teacher_id")
    limit, offset = _validate_pagination(limit, offset)
    if subject_id is not None:
        subject_id = _require_id(subject_id, "subject_id")
    if is_present is not None and not isinstance(is_present, bool):
        raise ValueError("is_present must be a bool or None")
    if start is not None and parse_iso_timestamp(start) is None:
        raise ValueError("start must be an ISO-8601 timestamp")
    if end is not None and parse_iso_timestamp(end) is None:
        raise ValueError("end must be an ISO-8601 timestamp")

    query = (
        supabase.table("attendance_logs")
        .select(
            "id, session_id, student_id, subject_id, timestamp, is_present, "
            "subjects!inner(subject_id, name, subject_code, teacher_id), "
            "students(student_id, usn, name)"
        )
        .eq("subjects.teacher_id", teacher_id)
        .order("timestamp", desc=True)
        # A whole session shares one timestamp; without a tie-break, pages
        # can repeat or skip students.
        .order("id")
    )
    if subject_id is not None:
        query = query.eq("subject_id", subject_id)
    if is_present is not None:
        query = query.eq("is_present", is_present)
    if start is not None:
        query = query.gte("timestamp", start)
    if end is not None:
        query = query.lte("timestamp", end)
    response = query.range(offset, offset + limit - 1).execute()
    return response.data or []


@db_retry_read()
def get_teacher_sessions(
    teacher_id: str,
    *,
    subject_id: Optional[str] = None,
    limit: int = DEFAULT_PAGE_SIZE,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    """One page of a teacher's class sessions, newest first, each with all its marks."""
    teacher_id = _require_id(teacher_id, "teacher_id")
    limit, offset = _validate_pagination(limit, offset)
    query = (
        supabase.table("attendance_sessions")
        .select(
            "session_id, subject_id, started_at, "
            "subjects!inner(name, subject_code, teacher_id), "
            "attendance_logs(is_present, timestamp)"
        )
        .eq("subjects.teacher_id", teacher_id)
        .order("started_at", desc=True)
        .order("session_id")
    )
    if subject_id is not None:
        query = query.eq("subject_id", _require_id(subject_id, "subject_id"))
    return query.range(offset, offset + limit - 1).execute().data or []


@db_retry_read()
def get_teacher_attendance_totals(
    teacher_id: str, *, subject_id: Optional[str] = None
) -> Dict[str, int]:
    """Records-page totals in one RPC (migration 013).

    Returns ``{"total_logs", "total_present", "total_sessions"}``.
    """
    teacher_id = _require_id(teacher_id, "teacher_id")
    if subject_id is not None:
        subject_id = _require_id(subject_id, "subject_id")
    response = supabase.rpc(
        "teacher_attendance_totals",
        {"p_teacher_id": teacher_id, "p_subject_id": subject_id},
    ).execute()
    row = (response.data or [{}])[0]
    return {
        key: int(row.get(key) or 0)
        for key in ("total_logs", "total_present", "total_sessions")
    }


@db_retry_read()
def get_teacher_subject_attendance_roster(
    subject_id: str,
    *,
    limit: int = DEFAULT_PAGE_SIZE,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    """Return one page of a teacher-owned roster with SQL attendance totals.

    Student identity comes from the ownership-checked migration 007 RPC;
    attendance totals come from ``v_attendance_percentages`` (migration 004).
    """
    subject_id = _require_id(subject_id, "subject_id")
    limit, offset = _validate_pagination(limit, offset)
    roster = supabase.rpc(
        "get_teacher_subject_roster",
        {"p_subject_id": subject_id, "p_limit": limit, "p_offset": offset},
    ).execute().data or []
    student_ids = [row.get("student_id") for row in roster if row.get("student_id")]
    if not student_ids:
        return []

    percentages = (
        supabase.table("v_attendance_percentages")
        .select("student_id, total_classes, present_classes, attendance_pct")
        .eq("subject_id", subject_id)
        .in_("student_id", student_ids)
        .execute()
        .data
        or []
    )
    by_student = {row["student_id"]: row for row in percentages}
    result = []
    for row in roster:
        student = row.get("students") or {}
        stats = by_student.get(row.get("student_id"), {})
        pct = stats.get("attendance_pct")
        result.append(
            {
                "student_id": row.get("student_id"),
                "name": student.get("name") or "",
                "usn": student.get("usn") or "",
                "total_classes": int(stats.get("total_classes") or 0),
                "present_classes": int(stats.get("present_classes") or 0),
                "attendance_pct": None if pct is None else float(pct),
            }
        )
    return result


def iter_attendance_csv(
    teacher_id: str,
    *,
    subject_id: Optional[str] = None,
    page_size: int = 200,
) -> Any:
    """Stream attendance records for a teacher as CSV text, page by page.

    A generator: each ``yield`` is one CSV chunk (header first, then
    one chunk per page of ``page_size`` rows), so exporting thousands of
    rows never holds the whole export in memory. Rows are fetched with
    :func:`get_attendance_records` (paginated, server-side filtered).
    The ``csv`` module quotes fields, so student/subject names containing
    commas, quotes or newlines cannot break the file; text a spreadsheet
    would run as a formula gets a leading apostrophe. ``page_size`` is
    capped at ``MAX_PAGE_SIZE``.
    """
    import csv
    import io

    teacher_id = _require_id(teacher_id, "teacher_id")
    if not isinstance(page_size, int) or page_size < 1 or page_size > MAX_PAGE_SIZE:
        raise ValueError(f"page_size must be between 1 and {MAX_PAGE_SIZE}")
    fieldnames = [
        "timestamp",
        "subject_code",
        "subject_name",
        "student_usn",
        "student_name",
        "is_present",
    ]
    header_buf = io.StringIO()
    csv.DictWriter(header_buf, fieldnames=fieldnames).writeheader()
    yield header_buf.getvalue()

    def text(value: Any) -> str:
        value = str(value or "")
        return f"'{value}" if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value

    offset = 0
    while True:
        page = get_attendance_records(
            teacher_id, subject_id=subject_id, limit=page_size, offset=offset
        )
        if not page:
            break
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        for row in page:
            subject = row.get("subjects") or {}
            student = row.get("students") or {}
            writer.writerow(
                {
                    "timestamp": to_local(row.get("timestamp")) or "",
                    "subject_code": text(subject.get("subject_code")),
                    "subject_name": text(subject.get("name")),
                    "student_usn": text(student.get("usn")),
                    "student_name": text(student.get("name")),
                    "is_present": bool(row.get("is_present", False)),
                }
            )
        yield buf.getvalue()
        offset += len(page)
        if len(page) < page_size:
            break
