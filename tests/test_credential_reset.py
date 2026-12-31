"""Forgot PIN / password and teacher registration, through the real API routes."""

import importlib.util
import os
import subprocess
import sys

import pytest

# Subprocess: other tests stub `fastapi` and `supabase`, which rest_api needs.
CODE = r'''
import os
from types import SimpleNamespace as NS
from fastapi import FastAPI
from fastapi.testclient import TestClient
from worker import rest_api as r

os.environ.update(API_INTERNAL_TOKEN="it", SUPABASE_ANON_KEY="anon")
writes, sent, failures = [], [], []
profiles = {"students": [{"student_id": "s-1"}], "teachers": []}

class Query:
    def __init__(self, table): self.table = table
    def __getattr__(self, name): return lambda *a, **k: self
    def execute(self): return NS(data=profiles[self.table])

def verify_otp(params):
    if params != {"email": "me@example.com", "token": "123456", "type": "email"}:
        raise r.AuthApiError("Token has expired or is invalid", 403, "otp_expired")

auth = NS(
    get_user=lambda jwt: NS(user=NS(id="u-1", email="me@bmsce.ac.in")),
    admin=NS(get_user_by_id=lambda uid: NS(user=NS(email="me@example.com"))),
    sign_in_with_otp=sent.append, verify_otp=verify_otp, sign_out=lambda options: None,
)
r._create_supabase_client = lambda url, key: NS(
    auth=auth, table=Query, postgrest=NS(auth=lambda jwt: None))
r.db.check_login_allowed = lambda identifier, kind: (len(failures) < 5, 0)
r.db.record_login_attempt = lambda *a: failures.append(a)
r.db.update_student_pin_hash = lambda sid, h: writes.append((sid, h)) or [
    {"student_id": sid, "usn": "U1", "name": "N", "pin_hash": h}]

app = FastAPI()
r.install_rest_api(app, NS(supabase_url="http://x", supabase_service_role_key="svc"))
api = TestClient(app)
H = {"Authorization": "Bearer jwt", "X-Internal-Token": "it"}
def reset(code, pin, headers=H, role="student"):
    return api.post(f"/api/v1/auth/{role}/reset", headers=headers,
                    json={"code": code, "new_credential": pin})

assert reset("123456", "4321", {"Authorization": "Bearer jwt"}).status_code == 401
assert api.post("/api/v1/auth/student/reset-code", headers=H).json() == {"email": "me@example.com"}
assert sent == [{"email": "me@example.com", "options": {"should_create_user": False}}]
assert api.post("/api/v1/auth/admin/reset-code", headers=H).status_code == 422
assert reset("123456", "longenough", role="teacher").status_code == 403  # no profile
assert reset("123456", "12").status_code == 422 and not failures  # bad PIN keeps the code
assert reset("000000", "4321").status_code == 400
assert failures == [("reset:u-1", "pin", False)] and not writes

ok = reset("123456", "4321")
assert ok.status_code == 200, ok.text
assert ok.json() == {"student_id": "s-1", "usn": "U1", "name": "N"}  # never the hash
assert len(writes) == 1 and r.verify_credential("4321", writes[0][1])[0]

for _ in range(4):
    reset("000000", "4321")
assert reset("123456", "4321").status_code == 429 and len(writes) == 1

# Teacher registration: the API supplies the account id and email, not the caller.
asked = []
r.db.request_teacher_account = lambda *a, **k: asked.append((a, k))
body = {"args": ["t1", "password", "T"], "kwargs": {"auth_user_id": "x", "email": "fake@x.y"}}
path = "/api/v1/internal/db/request_teacher_account"
assert api.post(path, headers=H, json=body).status_code == 200
assert asked == [(("t1", "password", "T"), {"auth_user_id": "u-1", "email": "me@example.com"})]
'''


def test_reset_and_teacher_registration_checks():
    # Not importorskip: importing the real fastapi here breaks test_phase2_worker's stub.
    if importlib.util.find_spec("fastapi") is None:
        pytest.skip("fastapi is not installed")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    subprocess.run([sys.executable, "-c", CODE], cwd=root, check=True)  # noqa: S603
