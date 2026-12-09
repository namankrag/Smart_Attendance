"""Records-page totals in one RPC (migration 013)."""

from pathlib import Path

import conftest as _conftest  # pytest-loaded conftest; see note in test_phase1.py

from src.database import db as dbmod

TEACHER = "33333333-3333-3333-3333-333333333333"
SUBJECT = "44444444-4444-4444-4444-444444444444"
MIGRATION = Path(__file__).resolve().parents[1] / "migrations" / "013_teacher_attendance_totals.sql"


def test_totals_come_from_one_rpc(monkeypatch):
    fake = _conftest.FakeSupabase()
    fake.rpc_data["teacher_attendance_totals"] = [
        {"total_logs": 44, "total_present": 20, "total_sessions": 8}
    ]
    monkeypatch.setattr(dbmod, "supabase", fake)

    assert dbmod.get_teacher_attendance_totals(TEACHER, subject_id=SUBJECT) == {
        "total_logs": 44,
        "total_present": 20,
        "total_sessions": 8,
    }
    assert fake.last_rpc == (
        "teacher_attendance_totals",
        {"p_teacher_id": TEACHER, "p_subject_id": SUBJECT},
    )


def test_totals_are_zero_when_nothing_is_visible(monkeypatch):
    monkeypatch.setattr(dbmod, "supabase", _conftest.FakeSupabase())
    assert dbmod.get_teacher_attendance_totals(TEACHER) == {
        "total_logs": 0,
        "total_present": 0,
        "total_sessions": 0,
    }


def test_migration_keeps_rls_and_blocks_anon():
    sql = MIGRATION.read_text(encoding="utf-8").lower()
    # Invoker rights: the caller's RLS applies, as it did to the old direct queries.
    assert "security invoker" in sql and "security definer" not in sql
    assert "revoke all on function public.teacher_attendance_totals(uuid, uuid) from public, anon" in sql
    assert "grant execute on function public.teacher_attendance_totals(uuid, uuid) to authenticated" in sql
