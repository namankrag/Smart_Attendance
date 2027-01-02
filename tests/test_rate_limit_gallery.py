"""Phase 0 items 3-4: gallery poisoning + DB rate limiting.
Old code: add_student_face_embedding had no re-auth, no similarity
check, and evicted the original template; there was no rate limiting.
"""
from datetime import datetime, timedelta, timezone
from src.database.rate_limit import (
    record_login_attempt, check_login_allowed,
)


def test_rate_limit_allows_under_five_failures(fake_db):
    now = datetime(2026, 11, 22, 12, 0, tzinfo=timezone.utc)
    for _ in range(4):
        record_login_attempt("1ms21cs001", "pin", False, client=fake_db)
    allowed, _ = check_login_allowed("1MS21CS001", "pin", client=fake_db, now=now)
    assert allowed is True


def test_student_auth_records_login_attempt_with_current_signature(monkeypatch):
    from src.screen import student_auth

    attempts = []
    monkeypatch.setattr(
        student_auth,
        "record_login_attempt",
        lambda identifier, kind, success: attempts.append((identifier, kind, success)),
    )

    student_auth._record_login_attempt("1MS21CS001", False, "pin")

    assert attempts == [("1MS21CS001", "pin", False)]


def test_locked_face_login_is_refused_when_the_api_returns_a_list(monkeypatch):
    from src.screen import student_auth

    # Over the data API the (allowed, retry_after) tuple arrives as a JSON list.
    monkeypatch.setattr(student_auth, "check_login_allowed", lambda *a, **k: [False, 900])
    assert student_auth._login_allowed("1MS21CS001", "face") == (False, 900)


def test_rate_limit_locks_out_after_five_and_expands(monkeypatch, fake_db):
    now = datetime(2026, 11, 22, 12, 0, tzinfo=timezone.utc)
    # Seed failures with explicit timestamps (fake client stores them).
    for _ in range(5):
        fake_db.tables["login_attempts"].append({
            "identifier": "1ms21cs001", "kind": "pin", "success": False,
            "attempted_at": (now - timedelta(minutes=1)).isoformat()})
    allowed, retry = check_login_allowed("1MS21CS001", "pin", client=fake_db, now=now)
    assert allowed is False and retry > 0 and retry <= 900
    # After the lockout expires, login is allowed again, but the next wrong
    # guess locks for twice as long: the old 15-minute window forgot the first five.
    later = now + timedelta(minutes=16)
    allowed, _ = check_login_allowed("1MS21CS001", "pin", client=fake_db, now=later)
    assert allowed is True
    fake_db.tables["login_attempts"].append({
        "identifier": "1ms21cs001", "kind": "pin", "success": False,
        "attempted_at": later.isoformat()})
    assert check_login_allowed("1MS21CS001", "pin", client=fake_db, now=later) == (False, 1800)
    next_day = later + timedelta(hours=25)
    assert check_login_allowed("1MS21CS001", "pin", client=fake_db, now=next_day)[0] is True


def test_face_locks_after_three_and_a_success_resets_only_face(fake_db):
    start = datetime(2026, 11, 22, 12, 0, tzinfo=timezone.utc)

    def attempts(kind, *results):
        """Record one attempt a minute, then return what the next one is told."""
        rows = fake_db.tables["login_attempts"] = [
            {"identifier": "u1", "kind": kind, "success": ok,
             "attempted_at": (start + timedelta(minutes=i)).isoformat()}
            for i, ok in enumerate(results)
        ]
        now = start + timedelta(minutes=len(rows) - 1)
        return check_login_allowed("u1", kind, client=fake_db, now=now)

    bad, good = False, True
    assert attempts("face", bad, bad) == (True, 0)
    assert attempts("face", bad, bad, bad) == (False, 900)
    assert attempts("face", bad, bad, bad, bad) == (False, 1800)
    assert attempts("face", bad, bad, bad, good) == (True, 0)
    assert attempts("face", bad, bad, good, bad, bad) == (True, 0)
    assert attempts("face", bad, bad, good, bad, bad, bad) == (False, 900)
    # A good PIN must not buy more guesses at someone else's.
    assert attempts("pin", bad, bad, bad, bad, good, bad) == (False, 900)
