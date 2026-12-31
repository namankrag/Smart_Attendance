"""Consent, age and section rules on the screens, and the API's Supabase clients.

Subprocesses: conftest stubs streamlit, fastapi and supabase, which these need.
"""

import importlib.util
import os
import subprocess
import sys

import pytest

STUDENT_SCREEN = r"""
from datetime import date
from unittest import mock
from streamlit.testing.v1 import AppTest
import src.screen.student_screen as s

created, calls = [], []
fakes = dict(
    require_google_login=lambda: None, require_supabase_auth=lambda: None,
    require_college_account=lambda: None, forgot_credential_button=lambda *a: None,
    get_student_subjects=lambda sid: [], get_student_attendance=lambda sid, limit, offset: [],
    get_access_summary=lambda sid: {
        "student": {}, "face_templates": {"count": 1}, "voice_templates": {"count": 0},
        "attendance": {"total_logs": 0}},
    create_student=lambda *a, **k: created.append((a, k)) or [
        {"student_id": "s-1", "name": a[0], "usn": k["usn"]}],
    withdraw_consent=lambda sid: calls.append("withdraw"),
    delete_my_biometric_data=lambda sid, **k: calls.append("delete") or {
        "face_templates_deleted": 1, "voice_templates_deleted": 0},
    train_classifier=lambda sid: calls.append(("forget", sid)),
)

PAGE = "from src.screen.student_screen import student_screen; student_screen()"

def register(consent, dob=None, adult=False):
    created.clear()
    at = AppTest.from_string(PAGE, default_timeout=30)
    at.session_state["show_student_reg"] = True
    at.run()
    at.text_input(key="reg_stud_name").input("Asha")
    at.text_input(key="reg_stud_usn").input("1CS21CS001")
    at.text_input(key="reg_stud_pin").input("1234")
    at.checkbox(key="reg_stud_consent").set_value(consent)
    at.checkbox(key="reg_stud_adult").set_value(adult)
    if dob:
        for part, value in zip(("day", "month", "year"), dob):
            at.selectbox(key=f"reg_stud_dob_{part}").set_value(value)
    at.button(key="btn_create_student_acc").click().run()
    assert not at.exception, at.exception
    return at

with mock.patch.multiple(s, **fakes):
    # No consent: an account with a PIN and no face, not a refusal.
    at = register(consent=False)
    assert created == [(("Asha", None), {"pin": "1234", "usn": "1CS21CS001"})]
    assert at.session_state["student_data"]["student_id"] == "s-1"

    # A taken USN is named, instead of "please try again".
    with mock.patch.object(s, "create_student", side_effect=s.DataApiError("USN is taken")):
        assert register(consent=False).error[0].value == "USN is taken"

    # A child's birth date wins over the "I am 18" box.
    this_year = date.today().year
    register(consent=True, dob=(1, 1, this_year - 12), adult=True)
    assert created and created[0][0] == ("Asha", None)

    # Adults, by date or by box, go on to the photo step.
    for kwargs in ({"dob": (1, 1, this_year - 25)}, {"adult": True}):
        at = register(consent=True, **kwargs)
        assert not created and "capture a face photo" in at.warning[0].value

    at = AppTest.from_string(PAGE, default_timeout=30)
    at.session_state["student_data"] = {"student_id": "s-1", "name": "Asha"}
    with mock.patch.object(s, "get_access_summary", side_effect=AssertionError):
        at.run()  # five queries, so not before the student opens the section
        assert not at.exception and not at.error, (at.exception, at.error)

    # A student with more records than one page holds: none may turn into an absence.
    logs = [{"id": n, "subject_id": "m", "is_present": True, "timestamp": f"t{n}"}
            for n in range(1500)]
    subject = {"subjects": {"subject_id": "m", "name": "Maths", "subject_code": "M1",
                            "session_timestamps": [log["timestamp"] for log in logs]}}
    cards = []
    with mock.patch.multiple(
        s, get_student_subjects=lambda sid: [subject],
        get_student_attendance=lambda sid, limit, offset: logs[offset:offset + limit],
        subject_card=lambda **k: cards.append(k["pct"])):
        at.run()
        assert not at.exception and cards == [100.0], (at.exception, cards)

    for button, expected in (
        ("privacy_withdraw_consent", ["withdraw", "delete", ("forget", "s-1")]),
        ("privacy_delete_biometrics", ["delete", ("forget", "s-1")]),
    ):
        calls.clear()
        at = AppTest.from_string(PAGE, default_timeout=30)
        at.session_state["student_data"] = {"student_id": "s-1", "name": "Asha"}
        at.run()
        at.button(key=button).click().run()
        assert not at.exception, at.exception
        assert calls == expected, calls
"""

API_CLIENTS = r"""
import os
from types import SimpleNamespace as NS
import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.database import config
from worker import rest_api as r

os.environ.update(API_INTERNAL_TOKEN="it", SUPABASE_ANON_KEY="anon")
seen = []
FACE = [1.0] + [0.0] * 127

def supabase(request):
    seen.append((request.url.path, request.headers["apikey"], request.headers["authorization"]))
    if request.url.path == "/auth/v1/user":
        name = request.headers["authorization"].split("-")[-1]
        return httpx.Response(200, json={
            "id": name, "email": f"{name}@bmsce.ac.in", "app_metadata": {}, "user_metadata": {},
            "aud": "authenticated", "created_at": "2026-01-01T00:00:00Z"})
    # Row level security: only the service role sees other students.
    rows = [{"student_id": "s-1", "face_embedding": FACE}]
    first = request.url.params.get("offset", "0") == "0"
    return httpx.Response(
        200, json=rows if first and request.headers["authorization"] == "Bearer svc" else [])

config._http_pool = lambda: httpx.Client(transport=httpx.MockTransport(supabase))
app = FastAPI()
r.install_rest_api(app, NS(supabase_url="http://sb", supabase_service_role_key="svc"))
api = TestClient(app)

def registered(who, face):
    reply = api.post("/api/v1/internal/db/is_face_registered",
                     headers={"Authorization": f"Bearer jwt-{who}", "X-Internal-Token": "it"},
                     json={"args": [face, 0.38]})
    assert reply.status_code == 200, reply.text
    return reply.json()

assert registered("alice", FACE) is True
assert registered("bob", FACE[::-1]) is False

# Wrong guesses count per Google account, so nobody can lock out a classmate.
counted = []
r.db.check_login_allowed = lambda who, kind, **k: counted.append(who) or [False, 60]
for path, body in (
    ("auth/student", {"identifier": "1CS21CS001", "pin": "1234"}),
    ("auth/teacher", {"username": "teach", "password": "secret"}),
    ("internal/db/check_login_allowed", {"args": ["1CS21CS001"], "kwargs": {"kind": "face"}}),
):
    reply = api.post(f"/api/v1/{path}", json=body,
                     headers={"Authorization": "Bearer jwt-alice", "X-Internal-Token": "it"})
    assert reply.status_code == (429 if "auth" in path else 200), reply.text
assert counted == ["alice"] * 3

# Clients share one connection pool, never each other's sign-in.
seen.clear()
for who in ("alice", "bob", "alice"):
    api.get("/api/v1/students/me", headers={"Authorization": f"Bearer jwt-{who}"})
assert seen == [("/rest/v1/students", "anon", f"Bearer jwt-{w}") for w in ("alice", "bob", "alice")]
"""

SIGN_INS = r"""
import threading, time
import httpx
import streamlit as st
from src.database import auth_session, config

def supabase(request):
    who = "alice" if b"alice" in request.content else "bob"
    user = {"id": who, "aud": "a", "created_at": "2026-01-01T00:00:00Z",
            "app_metadata": {}, "user_metadata": {}}
    if request.url.path.startswith("/rest"):
        seen.append(request.headers["authorization"])
        return httpx.Response(200, json=[])
    return httpx.Response(200, json={"access_token": f"jwt-{who}", "refresh_token": "r",
        "token_type": "bearer", "expires_in": 3600, "expires_at": int(time.time()) + 3600,
        "user": user})

seen = []
config._http_pool = lambda: httpx.Client(transport=httpx.MockTransport(supabase))
st.secrets = {"SUPABASE_URL": "http://sb", "SUPABASE_KEY": "anon"}
shared = config.get_supabase()
for who in ("alice", "bob"):
    st.session_state = {}
    auth_session.exchange_google_id_token(f"google-{who}")
    assert st.session_state["supabase_access_token"] == f"jwt-{who}"
    assert auth_session.refresh_supabase_session()
# Signing in used to turn the shared client into the last user, and leave a timer per client.
shared.table("students").select("usn").execute()
assert seen == ["Bearer anon"], seen
assert threading.active_count() == 1, threading.enumerate()
"""


@pytest.mark.parametrize(
    "code", [STUDENT_SCREEN, API_CLIENTS, SIGN_INS], ids=["student", "api", "sign-ins"]
)
def test_flow(code):
    # Not importorskip: importing the real fastapi here breaks test_phase2_worker's stub.
    if importlib.util.find_spec("fastapi") is None:
        pytest.skip("fastapi is not installed")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    subprocess.run([sys.executable, "-c", code], cwd=root, check=True)  # noqa: S603


def test_sections_of_one_subject_stay_apart(fake_db):
    from src.screen.teacher_roster import subject_label

    subjects = fake_db.tables["subjects"]  # one name and code, sections C and D
    assert len({subject_label(s) for s in subjects}) == len(subjects) == 2
