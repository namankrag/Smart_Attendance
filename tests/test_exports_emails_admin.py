"""CSV/PDF exports, low-attendance emails and the admin analytics route."""

import csv
import importlib.util
import io
import os
import subprocess
import sys

import pytest

from src.database import db

ROWS = [
    {
        "timestamp": "2026-12-01T09:00:00+00:00",
        "is_present": n % 2 == 0,
        "subjects": {"subject_code": "CS101", "name": "Algorithms"},
        "students": {"usn": f"U{n}", "name": "=HYPERLINK(1)" if n == 0 else "अनिल" * 20},
    }
    for n in range(60)
]


def _csv(monkeypatch):
    monkeypatch.setattr(
        db, "get_attendance_records", lambda *a, limit, offset, **k: ROWS[offset : offset + limit]
    )
    return "".join(db.iter_attendance_csv("11111111-1111-1111-1111-111111111111", page_size=25))


def test_csv_export_neutralises_formulas(monkeypatch):
    rows = list(csv.DictReader(io.StringIO(_csv(monkeypatch))))
    assert len(rows) == 60
    assert rows[0]["student_name"] == "'=HYPERLINK(1)"
    assert rows[1]["student_name"] == "अनिल" * 20


def test_pdf_export_has_every_page(monkeypatch):
    pytest.importorskip("fpdf")
    from src.ui.attendance_pdf import attendance_pdf

    pdf = attendance_pdf(_csv(monkeypatch), "Algorithms (CS101)")
    assert pdf.startswith(b"%PDF-") and pdf.count(b"/Type /Page\n") == 2


# Subprocess: other tests stub `fastapi` and `supabase`, which rest_api needs.
CODE = r'''
import base64, io, json, os
from types import SimpleNamespace as NS
from fastapi import FastAPI
from fastapi.testclient import TestClient
from worker import rest_api as r

for name in ("ADMIN_EMAILS", "RESEND_API_KEY", "EMAIL_FROM"):
    os.environ.pop(name, None)
os.environ["SUPABASE_ANON_KEY"] = "anon"
rpcs, posts, audits, errors = [], [], [], []
r.logger.error = lambda message, *args, **kwargs: errors.append(message % args)
signed_in = ["me@bmsce.ac.in"]
row = dict(present_classes=1, total_classes=2, attendance_pct=50, recently_emailed=False)
low = [dict(row, student_id=f"s{n}", student_name=f"N{n}", email=f"{n}@x.y") for n in range(102)]
low += [dict(row, student_id="a", student_name="A", email=None),
        dict(row, student_id="b", student_name="B", email="b@x.y", recently_emailed=True)]

class Query:
    def __init__(self, table): self.table = table
    def insert(self, rows): audits.extend(rows); return self
    def __getattr__(self, name): return lambda *a, **k: self
    def execute(self): return NS(data=[{"teacher_id": "t-1", "usn": "U1", "auth_user_id": "u-2",
                                        "attendance_logs": [{"count": 7}]}])

def rpc(name, params):
    rpcs.append(name)
    data = low if name == "low_attendance_recipients" else {"students": 1}
    return NS(execute=lambda: NS(data=data))

r._create_supabase_client = lambda url, key: NS(
    auth=NS(get_user=lambda jwt: NS(user=NS(id="u-1", email=signed_in[0])),
            admin=NS(get_user_by_id=lambda uid: NS(user=NS(email="Me@example.com")))),
    table=Query, rpc=rpc, postgrest=NS(auth=lambda jwt: None))
r.db.get_subject_by_id = lambda sid: {"teacher_id": sid, "name": "Algo\r\nBcc: x",
                                         "subject_code": "CS\n1"}

def urlopen(request, timeout):
    posts.append(request)
    if len(posts) == 2:
        raise r.urllib.request.HTTPError(request.full_url, 403, "no", {}, io.BytesIO(b"why not"))
    return io.BytesIO()
r.urllib.request.urlopen = urlopen

app = FastAPI()
r.install_rest_api(app, NS(supabase_url="http://x", supabase_service_role_key="svc"))
api = TestClient(app)
def headers(aal):
    claims = base64.urlsafe_b64encode(json.dumps({"aal": aal}).encode()).decode().rstrip("=")
    return {"Authorization": f"Bearer h.{claims}.s"}
def email(subject):
    return api.post(f"/api/v1/subjects/{subject}/low-attendance-emails", headers=headers("aal2"))

assert email("t-2").status_code == 403  # another teacher's subject
assert email("t-1").status_code == 503  # not set up
os.environ.update(RESEND_API_KEY="key", EMAIL_FROM="a@b.c")
assert not rpcs and not posts

ok = email("t-1")
assert ok.json() == {"sent": 100, "remaining": 2, "no_email": 1, "recent": 1}, ok.text
sent = json.loads(posts[0].data)
assert len(sent) == len(audits) == 100
assert sent[0]["to"] == ["0@x.y"] and "50% (1 of 2 classes)" in sent[0]["text"]
assert sent[0]["subject"] == 'Warning: Low attendance in "Algo Bcc: x" (CS 1)'
assert posts[0].get_header("User-agent") and posts[0].get_header("Idempotency-key")
assert email("t-1").status_code == 502 and len(audits) == 100  # refused: nothing recorded
assert "why not" in errors[0]

def admin(aal="aal2"):
    return api.get("/api/v1/admin/analytics", headers=headers(aal)).status_code
rpcs.clear()
assert admin() == 403  # ADMIN_EMAILS unset means nobody
os.environ["ADMIN_EMAILS"] = "other@example.com"
assert admin() == 403
os.environ["ADMIN_EMAILS"] = "other@example.com, me@example.com"
assert admin("aal1") == 403 and not rpcs
assert admin() == 200 and rpcs == ["admin_analytics"]

uid = "11111111-1111-1111-1111-111111111111"
def decide(aal="aal2"):
    base, h = "/api/v1/admin/teacher-requests", headers(aal)
    replies = (api.get(base, headers=h), api.post(f"{base}/{uid}/approve", headers=h),
               api.delete(f"{base}/{uid}", headers=h),
               api.get("/api/v1/admin/students/u1", headers=h),
               api.delete(f"/api/v1/admin/students/{uid}", headers=h))
    return [reply.status_code for reply in replies]
assert decide() == [200] * 5 and rpcs.pop() == "approve_teacher"
found = api.get("/api/v1/admin/students/u1", headers=headers("aal2")).json()
assert (found["email"], found["records"]) == ("Me@example.com", 7) and "auth_user_id" not in found
assert decide("aal1") == [403] * 5
os.environ["ADMIN_EMAILS"] = "other@example.com"
assert decide() == [403] * 5 and rpcs == ["admin_analytics"]

# Other Google accounts reach nothing but /admin, which has its own list.
os.environ["ADMIN_EMAILS"] = "me@example.com"
r._verified_tokens.clear()
for signed_in[0] in ("me@gmail.com", "me@bmsce.ac.in.evil.com", None):
    assert email("t-1").status_code == 403 and "@bmsce.ac.in" in email("t-1").text
    assert admin() == 200 and not r._verified_tokens
def session():
    return api.get("/api/v1/session", headers=headers("aal1")).status_code
assert session() == 403  # no email, no exceptions listed
os.environ["EXTRA_STUDENT_EMAILS"] = "old@gmail.com,"
assert session() == 403
signed_in[0] = "Old@gmail.com"
assert session() == 200
'''


def test_low_attendance_email_wording():
    from src.low_attendance import classes_needed_for_target, low_attendance_email

    # (1 + 2) / (2 + 2) = 75%; (1 + 5) / (2 + 5) = 85.7%, and 4 more would be 83.3%.
    assert [classes_needed_for_target(1, 2, t) for t in (75, 85)] == [2, 5]
    mail = low_attendance_email("<b>A</b>", "Maths & <i>Art</i>", "M&1", 1, 2, 50.0)
    course = "<strong>&quot;Maths &amp; &lt;i&gt;Art&lt;/i&gt;&quot; (M&amp;1)</strong>"
    assert course in mail["html"]
    assert "<b>A" not in mail["html"] and "<i>" not in mail["html"]
    for part in (mail["text"], mail["html"]):
        assert "attend the next 2 classes" in part and "attend the next 5 classes" in part
        assert "below 85%, you will not be eligible" in part and "(SEE)" in part


def test_email_and_admin_routes():
    # Not importorskip: importing the real fastapi here breaks test_phase2_worker's stub.
    if importlib.util.find_spec("fastapi") is None:
        pytest.skip("fastapi is not installed")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    subprocess.run([sys.executable, "-c", CODE], cwd=root, check=True)  # noqa: S603
