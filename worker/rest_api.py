"""Authenticated REST API for student, teacher, subject and attendance data."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import time
import urllib.error
import urllib.request
from typing import Any, Literal, Optional
from uuid import UUID

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from supabase import AuthApiError

from src.database import db, privacy, vector
from src.database.config import (
    COLLEGE_EMAIL_ERROR,
    create_supabase_client as _create_supabase_client,
    is_college_email,
    reset_request_supabase_client,
    set_request_supabase_client,
)
from src.database.auth import verify_credential
from src.low_attendance import EXPECTED_PCT, low_attendance_email

logger = logging.getLogger(__name__)

_EMAIL_BATCH_MAX = 100  # Resend's limit per batch call

_RATE_LIMIT_OPERATIONS = {
    "check_login_allowed",
    "record_login_attempt",
}
_SERVICE_ROLE_OPERATIONS = _RATE_LIMIT_OPERATIONS | {
    "request_teacher_account",
    "is_face_registered",
}
_DATABASE_MODULES = {"db": db, "privacy": privacy, "vector": vector}


class DatabaseCall(BaseModel):
    args: list[Any] = Field(default_factory=list)
    kwargs: dict[str, Any] = Field(default_factory=dict)


class SubjectCreate(BaseModel):
    subject_code: str = Field(min_length=3, max_length=20)
    name: str = Field(min_length=1, max_length=100)
    section: str = Field(min_length=1, max_length=30)


class EnrollmentCreate(BaseModel):
    student_id: str


class EnrollmentByUsn(BaseModel):
    usn: str = Field(min_length=1, max_length=100)


class JoinByCode(BaseModel):
    join_code: str = Field(min_length=1, max_length=100)


class StudentLogin(BaseModel):
    identifier: str = Field(min_length=1, max_length=100)
    pin: str = Field(min_length=4, max_length=6)


class TeacherLogin(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=256)


class CredentialReset(BaseModel):
    code: str = Field(pattern=r"^[0-9]{6,10}$")
    new_credential: str = Field(min_length=1, max_length=256)


class AttendanceRecord(BaseModel):
    student_id: str
    is_present: bool
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)


class AttendanceSessionCreate(BaseModel):
    method: Literal["face", "voice", "manual", "pin"]
    records: list[AttendanceRecord] = Field(max_length=1000)


class AttendanceUpdate(BaseModel):
    is_present: bool


# Each auth.get_user call is a full Supabase round trip; caching the verified
# token with its own client (authed with that token only, never shared across
# tokens) saves it. PostgREST still enforces JWT expiry.
# shortcut: per-process cache, a revoked session stays usable here for up to
# _TOKEN_CACHE_SECONDS; move to a shared store if the worker runs >1 replica.
_TOKEN_CACHE_SECONDS = 60.0
_TOKEN_CACHE_MAX = 1024
_verified_tokens: dict[str, tuple[float, str, Any]] = {}


def _cached_session(jwt: str) -> Optional[tuple[str, Any]]:
    """``(user_id, client)`` for a recently verified token, else ``None``."""
    hit = _verified_tokens.get(hashlib.sha256(jwt.encode("utf-8")).hexdigest())
    return (hit[1], hit[2]) if hit and hit[0] > time.monotonic() else None


def _remember_session(jwt: str, user_id: str, client: Any) -> None:
    if len(_verified_tokens) >= _TOKEN_CACHE_MAX:
        _verified_tokens.clear()
    key = hashlib.sha256(jwt.encode("utf-8")).hexdigest()
    _verified_tokens[key] = (time.monotonic() + _TOKEN_CACHE_SECONDS, user_id, client)


def _user_id(request: Request) -> str:
    return request.state.supabase_user_id


async def _with_user_client(request: Request, operation):
    def call():
        token = set_request_supabase_client(request.state.supabase_client)
        try:
            return operation()
        finally:
            reset_request_supabase_client(token)

    return await run_in_threadpool(call)


def _email_listed(variable: str, email: Optional[str]) -> bool:
    """True when a comma-separated email variable names ``email``. Unset means nobody."""
    listed = {e.strip().lower() for e in os.environ.get(variable, "").split(",")} - {""}
    return (email or "").lower() in listed


def _account_email(admin: Any, request: Request) -> str:
    email = admin.auth.admin.get_user_by_id(_user_id(request)).user.email
    if not email:
        raise HTTPException(status_code=422, detail="this account has no email address")
    return email


async def _admin_client(request: Request):
    """Service-role client, only for a caller listed in ADMIN_EMAILS who used MFA."""
    config = request.app.state.worker_config
    if not config.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="admin access is not configured")
    admin = _create_supabase_client(config.supabase_url, config.supabase_service_role_key)
    email = await run_in_threadpool(_account_email, admin, request)
    if not _email_listed("ADMIN_EMAILS", email):
        raise HTTPException(
            status_code=403, detail="This Google account is not an administrator."
        )
    if not _has_mfa(request):
        raise HTTPException(status_code=403, detail="Multi-factor sign-in is required.")
    return admin


def _has_mfa(request: Request) -> bool:
    """True for an aal2 token. The middleware has already verified the token."""
    payload = request.headers["authorization"].split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    return claims.get("aal") == "aal2"


async def _admin_query(request: Request, build):
    """Run the query ``build(client)`` returns, for administrators only."""
    admin = await _admin_client(request)
    try:
        return await run_in_threadpool(lambda: build(admin).execute().data)
    except Exception as exc:
        logger.exception("Admin request failed")
        raise HTTPException(status_code=500, detail="request could not be completed") from exc


def _send_emails(messages: list[dict[str, Any]], api_key: str) -> None:
    # Resend over HTTPS: Railway blocks SMTP below its Pro plan.
    body = json.dumps(messages).encode("utf-8")
    request = urllib.request.Request(
        "https://api.resend.com/emails/batch",
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "attendance-api/1.0",  # Resend rejects calls without one
            # A double click or retry with the same content is sent once.
            "Idempotency-Key": hashlib.sha256(body).hexdigest(),
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=10):  # noqa: S310 # nosec B310 - fixed https URL
            pass
    except urllib.error.HTTPError as exc:
        # The status alone does not say why; Resend explains it in the body.
        logger.error("Resend refused the emails: %s", exc.read(1000).decode("utf-8", "replace"))
        raise


async def _call_module(request: Request, module_name: str, name: str, *args, **kwargs):
    module = _DATABASE_MODULES.get(module_name)
    fn = getattr(module, name, None) if module is not None else None
    if not callable(fn):
        raise HTTPException(status_code=404, detail="database operation not found")

    client = request.state.supabase_client
    if module_name == "db" and name in _SERVICE_ROLE_OPERATIONS:
        key = request.app.state.worker_config.supabase_service_role_key
        if not key:
            raise HTTPException(status_code=503, detail="login rate limit store is not configured")
        client = _create_supabase_client(request.app.state.worker_config.supabase_url, key)
    if module_name == "vector" and name in {"match_faces", "find_duplicate_face_owner"}:
        key = request.app.state.worker_config.supabase_service_role_key
        if not key:
            raise HTTPException(status_code=503, detail="face matching is not configured")
        client = _create_supabase_client(request.app.state.worker_config.supabase_url, key)
        subject_id = (
            args[0] if name == "match_faces" and args else kwargs.get("subject_id")
        )
        if subject_id is not None:
            teacher_id = await _profile_id(request, "teachers", "teacher_id")
            subject = await _db(request, "get_subject_by_id", str(subject_id))
            if not subject or str(subject.get("teacher_id")) != teacher_id:
                raise HTTPException(status_code=403, detail="not authorized for this subject")

    if module_name == "db" and name in {"create_student", "request_teacher_account"}:
        kwargs["auth_user_id"] = _user_id(request)
    if module_name == "db" and name == "request_teacher_account":
        kwargs["email"] = await run_in_threadpool(_account_email, client, request)

    def call():
        token = set_request_supabase_client(client)
        try:
            result = fn(*args, **kwargs)
            if name == "iter_attendance_csv":
                return list(result)
            return result
        finally:
            reset_request_supabase_client(token)

    try:
        return await run_in_threadpool(call)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail="not authorized for this record") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("REST database operation failed: %s", name)
        raise HTTPException(status_code=500, detail="request could not be completed") from exc


async def _db(request: Request, name: str, *args, **kwargs):
    return await _call_module(request, "db", name, *args, **kwargs)


async def _profile_id(request: Request, table: str, id_column: str) -> str:
    def query():
        return (
            request.state.supabase_client.table(table)
            .select(id_column)
            .eq("auth_user_id", _user_id(request))
            .limit(1)
            .execute()
        )

    response = await _with_user_client(request, query)
    rows = response.data or []
    if not rows:
        raise HTTPException(
            status_code=403,
            detail=f"no {table[:-1]} profile is linked to this account",
        )
    return str(rows[0][id_column])


def install_rest_api(app: FastAPI, worker_config) -> None:
    """Register `/api/v1` routes and verify Supabase JWTs per request."""
    app.state.worker_config = worker_config
    router = APIRouter(prefix="/api/v1", tags=["attendance data"])

    @app.middleware("http")
    async def authenticate_data_api(request: Request, call_next):
        if not request.url.path.startswith("/api/v1/"):
            return await call_next(request)

        if "/internal/" in request.url.path or "/auth/" in request.url.path:
            expected = os.environ.get("API_INTERNAL_TOKEN", "")
            supplied = request.headers.get("x-internal-token", "")
            if not expected:
                return JSONResponse(
                    {"detail": "internal API token is not configured"}, status_code=503
                )
            if not supplied or not hmac.compare_digest(
                supplied.encode("utf-8"), expected.encode("utf-8")
            ):
                return JSONResponse({"detail": "invalid internal API token"}, status_code=401)

        auth = request.headers.get("authorization", "")
        scheme, _, jwt = auth.partition(" ")
        if scheme.lower() != "bearer" or not jwt.strip():
            return JSONResponse({"detail": "Supabase bearer token required"}, status_code=401)

        url = worker_config.supabase_url or os.environ.get("SUPABASE_URL", "")
        anon_key = (
            os.environ.get("SUPABASE_ANON_KEY")
            or os.environ.get("SUPABASE_KEY", "")
        )
        if not url or not anon_key:
            return JSONResponse(
                {"detail": "Supabase API credentials are not configured"},
                status_code=503,
            )

        cached = _cached_session(jwt.strip())
        if cached is not None:
            user_id, client = cached
        else:
            client = _create_supabase_client(url, anon_key)
            try:
                result = await run_in_threadpool(client.auth.get_user, jwt.strip())
                user = getattr(result, "user", None)
                user_id = getattr(user, "id", None)
                if not user_id:
                    raise ValueError("missing user id")
            except Exception:
                return JSONResponse(
                    {"detail": "invalid or expired Supabase token"}, status_code=401
                )
            email = getattr(user, "email", None)
            allowed = is_college_email(email) or _email_listed("EXTRA_STUDENT_EMAILS", email)
            # Admin routes check ADMIN_EMAILS instead, which may list other domains.
            if not allowed and not request.url.path.startswith("/api/v1/admin/"):
                return JSONResponse({"detail": COLLEGE_EMAIL_ERROR}, status_code=403)
            client.postgrest.auth(jwt.strip())
            if allowed:  # a cached session skips the check above
                _remember_session(jwt.strip(), str(user_id), client)
        request.state.supabase_client = client
        request.state.supabase_user_id = str(user_id)
        return await call_next(request)

    def admin_client():
        key = worker_config.supabase_service_role_key
        if not key:
            raise HTTPException(status_code=503, detail="credential service is not configured")
        return _create_supabase_client(worker_config.supabase_url, key)

    def bind_profile(client, table: str, id_column: str, row: dict, user_id: str) -> None:
        profile = (
            client.table(table)
            .select("auth_user_id")
            .eq(id_column, row[id_column])
            .limit(1)
            .execute()
        )
        linked_user_id = (profile.data or [{}])[0].get("auth_user_id")
        if linked_user_id and str(linked_user_id) != user_id:
            raise HTTPException(status_code=401, detail="invalid credentials")
        if linked_user_id:
            return
        response = (
            client.table(table)
            .update({"auth_user_id": user_id})
            .eq(id_column, row[id_column])
            .is_("auth_user_id", "null")
            .execute()
        )
        if not response.data:
            latest = (
                client.table(table)
                .select("auth_user_id")
                .eq(id_column, row[id_column])
                .limit(1)
                .execute()
            )
            linked_user_id = (latest.data or [{}])[0].get("auth_user_id")
            if not linked_user_id or str(linked_user_id) != user_id:
                raise HTTPException(status_code=401, detail="invalid credentials")

    # Wrong PINs and passwords count against the Google account that sends them.
    # Counted per student, a classmate could lock a student out, or try the same
    # PIN on everyone.
    @router.post("/auth/student")
    async def authenticate_student(body: StudentLogin, request: Request):
        identifier = body.identifier.strip()
        attempts = _user_id(request)
        client = admin_client()

        def authenticate():
            token = set_request_supabase_client(client)
            try:
                allowed, _ = db.check_login_allowed(attempts, "pin", client=client)
                if not allowed:
                    raise HTTPException(status_code=429, detail="too many failed attempts")
                student = db.get_student_for_login(identifier)
                if not student or not student.get("pin_hash"):
                    db.record_login_attempt(attempts, "pin", False, client=client)
                    raise HTTPException(status_code=401, detail="invalid credentials")
                ok, needs_rehash = verify_credential(body.pin, student["pin_hash"])
                db.record_login_attempt(attempts, "pin", ok, client=client)
                if not ok:
                    raise HTTPException(status_code=401, detail="invalid credentials")
                bind_profile(client, "students", "student_id", student, _user_id(request))
                if needs_rehash:
                    db.update_student_pin_hash(
                        str(student["student_id"]), db.hash_pin(body.pin)
                    )
                return {
                    "student_id": str(student["student_id"]),
                    "usn": student.get("usn"),
                    "name": student.get("name"),
                }
            finally:
                reset_request_supabase_client(token)

        return await run_in_threadpool(authenticate)

    @router.post("/auth/teacher")
    async def authenticate_teacher(body: TeacherLogin, request: Request):
        username = body.username.strip().lower()
        attempts = _user_id(request)
        client = admin_client()

        def authenticate():
            token = set_request_supabase_client(client)
            try:
                allowed, _ = db.check_login_allowed(attempts, "teacher", client=client)
                if not allowed:
                    raise HTTPException(status_code=429, detail="too many failed attempts")
                result = db.teacher_login_with_rehash(username, body.password)
                if not result:
                    db.record_login_attempt(attempts, "teacher", False, client=client)
                    raise HTTPException(status_code=401, detail="invalid credentials")
                teacher, needs_rehash = result
                db.record_login_attempt(attempts, "teacher", True, client=client)
                bind_profile(client, "teachers", "teacher_id", teacher, _user_id(request))
                if needs_rehash:
                    db.update_teacher_password_hash(
                        str(teacher["teacher_id"]), db.hash_password(body.password)
                    )
                return {
                    "teacher_id": str(teacher["teacher_id"]),
                    "username": teacher.get("username"),
                    "name": teacher.get("name"),
                }
            finally:
                reset_request_supabase_client(token)

        return await run_in_threadpool(authenticate)

    # The profile lookups use the caller's own token, so RLS limits a reset to
    # the caller's profile and still requires aal2 (MFA) for teachers.
    @router.post("/auth/{role}/reset-code")
    async def send_reset_code(role: Literal["student", "teacher"], request: Request):
        await _profile_id(request, f"{role}s", f"{role}_id")
        email = await run_in_threadpool(_account_email, admin_client(), request)

        def send():
            admin_client().auth.sign_in_with_otp(
                {"email": email, "options": {"should_create_user": False}}
            )

        try:
            await run_in_threadpool(send)
        except Exception as exc:
            logger.exception("Reset code could not be sent")
            raise HTTPException(
                status_code=502,
                detail="Could not send the code. Wait a minute and try again.",
            ) from exc
        return {"email": email}

    @router.post("/auth/{role}/reset")
    async def reset_credential(
        role: Literal["student", "teacher"], body: CredentialReset, request: Request
    ):
        profile_id = await _profile_id(request, f"{role}s", f"{role}_id")
        # Hash first: a rejected PIN or password must not use up the code.
        try:
            if role == "student":
                new_hash = db.hash_pin(body.new_credential)
            elif len(body.new_credential) < db.TEACHER_PASSWORD_MIN_LENGTH:
                raise ValueError(
                    f"Password must be at least {db.TEACHER_PASSWORD_MIN_LENGTH} characters"
                )
            else:
                new_hash = db.hash_password(body.new_credential)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        # login_attempts.kind has a CHECK constraint, so the prefix separates
        # reset guesses from sign-in guesses.
        attempt = (f"reset:{_user_id(request)}", "pin" if role == "student" else "teacher")
        allowed, _ = await _db(request, "check_login_allowed", *attempt)
        if not allowed:
            raise HTTPException(status_code=429, detail="Too many wrong codes. Try again later.")

        email = await run_in_threadpool(_account_email, admin_client(), request)
        # Own client: verify_otp signs its client in, which must not leak elsewhere.
        otp_client = admin_client()
        try:
            await run_in_threadpool(
                otp_client.auth.verify_otp,
                {"email": email, "token": body.code, "type": "email"},
            )
        except AuthApiError as exc:
            await _db(request, "record_login_attempt", *attempt, False)
            # 400, not 401: the UI client retries a 401 with a refreshed token.
            raise HTTPException(
                status_code=400, detail="That code is wrong or has expired."
            ) from exc
        try:
            # Only the check was wanted; end the extra session it created.
            await run_in_threadpool(otp_client.auth.sign_out, {"scope": "local"})
        except Exception:
            logger.exception("Could not end the reset verification session")

        update = "update_student_pin_hash" if role == "student" else "update_teacher_password_hash"
        rows = await _db(request, update, profile_id, new_hash)
        if not rows:
            raise HTTPException(status_code=500, detail="request could not be completed")
        login_name = "usn" if role == "student" else "username"
        return {key: rows[0].get(key) for key in (f"{role}_id", login_name, "name")}

    @router.post("/internal/{module_name}/{operation}", include_in_schema=False)
    async def call_existing_database_function(
        module_name: str, operation: str, body: DatabaseCall, request: Request
    ):
        module = _DATABASE_MODULES.get(module_name)
        if (
            module is None
            or operation not in getattr(module, "__all__", ())
            or operation.startswith("_")
        ):
            raise HTTPException(status_code=404, detail="database operation not found")
        if not callable(getattr(module, operation, None)):
            raise HTTPException(status_code=404, detail="database operation not found")
        if operation in _RATE_LIMIT_OPERATIONS:
            body.args[:1] = [_user_id(request)]  # as in /auth/student
        result = await _call_module(
            request, module_name, operation, *body.args, **body.kwargs
        )
        return result

    @router.get("/students/me")
    async def student_profile(request: Request):
        def query():
            response = (
                request.state.supabase_client.table("students")
                .select("student_id, usn, name")
                .eq("auth_user_id", _user_id(request))
                .limit(1)
                .execute()
            )
            return response.data or []

        rows = await _with_user_client(request, query)
        if not rows:
            raise HTTPException(status_code=404, detail="student profile not found")
        return rows[0]

    @router.get("/students/me/subjects")
    async def student_subjects(
        request: Request,
        limit: int = Query(100, ge=1, le=1000),
        offset: int = Query(0, ge=0),
    ):
        student_id = await _profile_id(request, "students", "student_id")
        return await _db(request, "get_student_subjects", student_id, limit, offset)

    @router.get("/students/me/attendance")
    async def student_attendance(
        request: Request,
        limit: int = Query(100, ge=1, le=1000),
        offset: int = Query(0, ge=0),
    ):
        student_id = await _profile_id(request, "students", "student_id")
        return await _db(request, "get_student_attendance", student_id, limit, offset)

    @router.post("/students/me/enrollments", status_code=201)
    async def join_subject(body: JoinByCode, request: Request):
        await _profile_id(request, "students", "student_id")

        def join():
            response = request.state.supabase_client.rpc(
                "enroll_student_by_join_code", {"p_join_code": body.join_code.strip()}
            ).execute()
            return response.data

        try:
            return await _with_user_client(request, join)
        except Exception as exc:
            if "P0002" in str(exc) or "join code not found" in str(exc).lower():
                raise HTTPException(status_code=404, detail="join code not found") from exc
            logger.exception("Student join by code failed")
            raise HTTPException(status_code=500, detail="request could not be completed") from exc

    @router.delete("/students/me/enrollments/{subject_id}")
    async def leave_subject(subject_id: str, request: Request):
        await _profile_id(request, "students", "student_id")

        def leave():
            response = request.state.supabase_client.rpc(
                "unenroll_student_self", {"p_subject_id": subject_id}
            ).execute()
            return response.data

        try:
            return await _with_user_client(request, leave)
        except Exception as exc:
            raise HTTPException(status_code=404, detail="enrollment not found") from exc

    @router.get("/teachers/me/subjects")
    async def teacher_subjects(
        request: Request,
        limit: int = Query(100, ge=1, le=1000),
        offset: int = Query(0, ge=0),
    ):
        teacher_id = await _profile_id(request, "teachers", "teacher_id")
        return await _db(request, "get_teacher_subjects", teacher_id, limit, offset)

    @router.get("/teachers/me/attendance")
    async def teacher_attendance(
        request: Request,
        subject_id: Optional[str] = None,
        is_present: Optional[bool] = None,
        start: Optional[str] = None,
        end: Optional[str] = None,
        limit: int = Query(100, ge=1, le=1000),
        offset: int = Query(0, ge=0),
    ):
        teacher_id = await _profile_id(request, "teachers", "teacher_id")
        return await _db(
            request,
            "get_attendance_records",
            teacher_id,
            subject_id=subject_id,
            is_present=is_present,
            start=start,
            end=end,
            limit=limit,
            offset=offset,
        )

    @router.post("/subjects", status_code=201)
    async def create_subject(body: SubjectCreate, request: Request):
        teacher_id = await _profile_id(request, "teachers", "teacher_id")
        rows = await _db(
            request,
            "create_subject",
            body.subject_code,
            body.name,
            body.section,
            teacher_id,
        )
        return rows[0] if rows else {}

    @router.get("/subjects/by-join-code/{join_code}")
    async def preview_subject_by_join_code(join_code: str, request: Request):
        key = request.app.state.worker_config.supabase_service_role_key
        if not key:
            raise HTTPException(
                status_code=503,
                detail="subject invitation lookup is not configured",
            )

        def lookup():
            response = (
                _create_supabase_client(request.app.state.worker_config.supabase_url, key)
                .table("subjects")
                .select("subject_id, subject_code, name, section, teacher_id")
                .eq("join_code", join_code.strip())
                .limit(1)
                .execute()
            )
            return response.data or []

        rows = await run_in_threadpool(lookup)
        if not rows:
            raise HTTPException(status_code=404, detail="join code not found")
        return rows[0]

    @router.get("/subjects/{subject_id}")
    async def get_subject(subject_id: str, request: Request):
        subject = await _db(request, "get_subject_by_id", subject_id)
        if not subject:
            raise HTTPException(status_code=404, detail="subject not found")
        subject.pop("join_code", None)
        return subject

    @router.get("/subjects/{subject_id}/students")
    async def subject_students(
        subject_id: str,
        request: Request,
        limit: int = Query(100, ge=1, le=1000),
        offset: int = Query(0, ge=0),
    ):
        rows = await _db(request, "get_enrolled_students", subject_id, limit, offset)
        for row in rows:
            student = row.get("students")
            if isinstance(student, dict):
                student.pop("face_embedding", None)
                student.pop("voice_embedding", None)
        return rows

    @router.post("/subjects/{subject_id}/enrollments", status_code=201)
    async def enroll_student(subject_id: str, body: EnrollmentCreate, request: Request):
        await _profile_id(request, "teachers", "teacher_id")
        return await _db(request, "enroll_student_to_subject", body.student_id, subject_id)

    @router.post("/subjects/{subject_id}/enrollments/by-usn", status_code=201)
    async def enroll_student_by_usn(subject_id: str, body: EnrollmentByUsn, request: Request):
        await _profile_id(request, "teachers", "teacher_id")

        def enroll():
            response = request.state.supabase_client.rpc(
                "enroll_student_by_usn",
                {"p_subject_id": subject_id, "p_usn": body.usn.strip()},
            ).execute()
            return response.data

        try:
            return await _with_user_client(request, enroll)
        except Exception as exc:
            message = str(exc).lower()
            if "p0002" in message or "student not found" in message:
                raise HTTPException(status_code=404, detail="student not found") from exc
            if "42501" in message or "not authorized" in message:
                raise HTTPException(
                    status_code=403, detail="not authorized for this subject"
                ) from exc
            logger.exception("Teacher roster enrollment by USN failed")
            raise HTTPException(status_code=500, detail="request could not be completed") from exc

    @router.delete("/subjects/{subject_id}/enrollments/{student_id}")
    async def unenroll_student(subject_id: str, student_id: str, request: Request):
        await _profile_id(request, "teachers", "teacher_id")
        return await _db(request, "unenroll_student_to_subject", student_id, subject_id)

    @router.post("/subjects/{subject_id}/sessions", status_code=201)
    async def create_attendance_session(
        subject_id: str, body: AttendanceSessionCreate, request: Request
    ):
        teacher_id = await _profile_id(request, "teachers", "teacher_id")
        if len({row.student_id for row in body.records}) != len(body.records):
            raise HTTPException(status_code=422, detail="student_id values must be unique")
        enrolled = await _db(request, "get_enrolled_students", subject_id, limit=1000, offset=0)
        enrolled_ids = {row.get("student_id") for row in enrolled}
        if not all(row.student_id in enrolled_ids for row in body.records):
            raise HTTPException(
                status_code=403,
                detail="attendance records must be for enrolled students",
            )
        return await _db(
            request,
            "save_attendance_session",
            subject_id,
            teacher_id,
            body.method,
            [row.model_dump() for row in body.records],
        )

    @router.post("/subjects/{subject_id}/low-attendance-emails")
    async def email_low_attendance(subject_id: str, request: Request):
        # RLS returns a teacher profile only to an MFA (aal2) session.
        teacher_id = await _profile_id(request, "teachers", "teacher_id")
        subject = await _db(request, "get_subject_by_id", subject_id)
        if not subject or str(subject.get("teacher_id")) != teacher_id:
            raise HTTPException(status_code=403, detail="not authorized for this subject")
        api_key, sender = os.environ.get("RESEND_API_KEY"), os.environ.get("EMAIL_FROM")
        if not api_key or not sender:
            raise HTTPException(
                status_code=503,
                detail="Email is not set up. Ask the administrator to add RESEND_API_KEY "
                "and EMAIL_FROM.",
            )
        course, code = (" ".join(str(subject[key]).split()) for key in ("name", "subject_code"))

        def send():
            admin = admin_client()
            low = admin.rpc(
                "low_attendance_recipients",
                {"p_subject_id": subject_id, "p_threshold": EXPECTED_PCT},
            ).execute().data or []
            due = [row for row in low if row["email"] and not row["recently_emailed"]]
            batch = due[:_EMAIL_BATCH_MAX]
            if batch:
                _send_emails(
                    [
                        {
                            "from": sender,
                            "to": [row["email"]],
                            **low_attendance_email(
                                row["student_name"],
                                course,
                                code,
                                row["present_classes"],
                                row["total_classes"],
                                float(row["attendance_pct"]),
                            ),
                        }
                        for row in batch
                    ],
                    api_key,
                )
                try:
                    admin.table("audit_log").insert(
                        [
                            {
                                "actor_id": teacher_id,
                                "action": "low_attendance_email",
                                "table_name": "students",
                                "record_id": row["student_id"],
                                "details": {"subject_id": subject_id},
                            }
                            for row in batch
                        ]
                    ).execute()
                except Exception:
                    # The emails are out, so report them as sent.
                    logger.exception("Could not record low-attendance emails")
            return {
                "sent": len(batch),
                "remaining": len(due) - len(batch),
                "no_email": sum(not row["email"] for row in low),
                "recent": sum(bool(row["email"] and row["recently_emailed"]) for row in low),
            }

        try:
            return await run_in_threadpool(send)
        except HTTPException:
            raise
        except Exception as exc:
            logger.exception("Low-attendance emails failed")
            raise HTTPException(
                status_code=502, detail="Could not send the emails. Please try again later."
            ) from exc

    @router.get("/session")
    async def session():
        return {"allowed": True}  # the middleware refuses accounts that may not sign in

    @router.get("/admin/analytics")
    async def admin_analytics(request: Request):
        return await _admin_query(
            request,
            lambda admin: admin.rpc("admin_analytics", {"p_threshold": EXPECTED_PCT}),
        )

    @router.get("/admin/teacher-requests")
    async def teacher_requests(request: Request):
        return await _admin_query(
            request,
            lambda admin: admin.table("teacher_requests")
            .select("auth_user_id, email, username, name, requested_at")
            .order("requested_at")
            .limit(100),
        )

    @router.post("/admin/teacher-requests/{auth_user_id}/approve")
    async def approve_teacher(auth_user_id: UUID, request: Request):
        email = await _admin_query(
            request,
            lambda admin: admin.rpc("approve_teacher", {"p_auth_user_id": str(auth_user_id)}),
        )
        if not email:
            raise HTTPException(status_code=404, detail="This request is no longer waiting.")
        logger.info("Teacher %s approved by %s", auth_user_id, _user_id(request))
        return {"email": email}

    @router.delete("/admin/teacher-requests/{auth_user_id}")
    async def reject_teacher(auth_user_id: UUID, request: Request):
        await _admin_query(
            request,
            lambda admin: admin.table("teacher_requests")
            .delete()
            .eq("auth_user_id", str(auth_user_id)),
        )
        return {"rejected": True}

    @router.get("/admin/students/{usn}")
    async def find_student(usn: str, request: Request):
        admin = await _admin_client(request)

        def find():
            rows = (
                admin.table("students")
                .select("student_id, usn, name, auth_user_id, attendance_logs(count)")
                .eq("usn", usn.strip().upper())
                .execute()
            ).data
            if not rows:
                raise HTTPException(status_code=404, detail="No student has this USN.")
            student = rows[0]
            user_id = student.pop("auth_user_id")
            student["email"] = (
                admin.auth.admin.get_user_by_id(user_id).user.email if user_id else None
            )
            student["records"] = student.pop("attendance_logs")[0]["count"]
            return student

        return await run_in_threadpool(find)

    # Enrolments, attendance, consent and templates go with it (ON DELETE CASCADE).
    @router.delete("/admin/students/{student_id}")
    async def remove_student(student_id: UUID, request: Request):
        await _admin_query(
            request,
            lambda admin: admin.table("students").delete().eq("student_id", str(student_id)),
        )
        logger.info("Student %s removed by %s", student_id, _user_id(request))
        return {"removed": True}

    @router.patch("/attendance/{log_id}")
    async def update_attendance(log_id: int, body: AttendanceUpdate, request: Request):
        teacher_id = await _profile_id(request, "teachers", "teacher_id")
        return await _db(
            request,
            "update_attendance_status",
            log_id,
            body.is_present,
            teacher_id=teacher_id,
        )

    @router.delete("/subjects/{subject_id}")
    async def delete_subject(subject_id: str, request: Request):
        teacher_id = await _profile_id(request, "teachers", "teacher_id")
        return await _db(
            request,
            "delete_subject_transactional",
            subject_id,
            teacher_id=teacher_id,
        )

    app.include_router(router)
