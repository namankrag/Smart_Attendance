"""Phase 0 items 7-10: roster, join codes, ownership, pagination,
idempotent writes. Old code: subject_code was the join key, no
ownership checks, unbounded reads, plain-insert attendance duplicates.
"""

import pytest
from src.database import db as dbmod
from src.database.roster import parse_roster_csv, validate_usn

TEACHER = "33333333-3333-3333-3333-333333333333"
OTHER_TEACHER = "99999999-9999-9999-9999-999999999999"
SUBJECT = "44444444-4444-4444-4444-444444444444"
STUDENT = "11111111-1111-1111-1111-111111111111"


def test_roster_parses_and_dedupes_by_usn():
    rows = parse_roster_csv(
        b"usn,name,subject_code\n1ms21cs001,Asha,MPW\n1MS21CS001,Asha,MPW\n1MS21CS002,Ben,MPW\n"
    )
    assert [r["usn"] for r in rows] == ["1MS21CS001", "1MS21CS002"]
    assert rows[0]["subject_code"] == "MPW"


def test_roster_rejects_bad_rows_with_row_number():
    with pytest.raises(ValueError) as exc:
        parse_roster_csv("usn,name,subject_code\n,NoName,MPW\n")
    assert "Row 2" in str(exc.value)
    with pytest.raises(ValueError):
        parse_roster_csv("usn,name\n1MS21CS001,Asha\n")


def test_validate_usn_canonicalises():
    assert validate_usn(" 1ms21cs001 ") == "1MS21CS001"
    with pytest.raises(ValueError):
        validate_usn("")


def test_create_subject_generates_join_code(monkeypatch, fake_db):
    monkeypatch.setattr(dbmod, "supabase", fake_db)
    rows = dbmod.create_subject("CS101", "Intro", "A", TEACHER)
    assert rows[0]["join_code"]
    assert rows[0]["join_code"] != "CS101"


def test_get_enrolled_students(monkeypatch, fake_db):
    monkeypatch.setattr(dbmod, "supabase", fake_db)
    fake_db.rpc_data["get_teacher_subject_roster"] = [{"student_id": STUDENT}]
    assert dbmod.get_enrolled_students(SUBJECT, limit=50) == [{"student_id": STUDENT}]
    assert fake_db.last_rpc == (
        "get_teacher_subject_roster",
        {"p_subject_id": SUBJECT, "p_limit": 50, "p_offset": 0},
    )


def test_ownership_checks_block_other_teacher(monkeypatch, fake_db):
    monkeypatch.setattr(dbmod, "supabase", fake_db)
    with pytest.raises(PermissionError):
        dbmod.get_session_details(SUBJECT, "2026-09-20T09:41:07+00:00", teacher_id=OTHER_TEACHER)
    # A log that exists, in this teacher's subject, must be blocked for
    # the other teacher (PermissionError, not ValueError) and allowed
    # for the owner.
    fake_db.tables["attendance_logs"].append(
        {
            "id": "log-1",
            "session_id": "sess-1",
            "student_id": STUDENT,
            "subject_id": SUBJECT,
            "timestamp": "2026-09-20T09:41:07+00:00",
            "is_present": False,
        }
    )
    with pytest.raises(PermissionError):
        dbmod.update_attendance_status("log-1", True, teacher_id=OTHER_TEACHER)
    assert dbmod.update_attendance_status("log-1", True, teacher_id=TEACHER)
    assert fake_db.tables["attendance_logs"][0]["is_present"] is True
    # A nonexistent log is a ValueError, not an ownership bypass.
    with pytest.raises(ValueError):
        dbmod.update_attendance_status("nope", True, teacher_id=TEACHER)
    with pytest.raises(PermissionError):
        dbmod.delete_subject_transactional(SUBJECT, teacher_id=OTHER_TEACHER)
    assert fake_db.tables["subjects"]  # nothing deleted


def test_update_attendance_status_accepts_bigint_log_id(monkeypatch, fake_db):
    monkeypatch.setattr(dbmod, "supabase", fake_db)
    log = {
        "id": 173,
        "session_id": "sess-1",
        "student_id": STUDENT,
        "subject_id": SUBJECT,
        "timestamp": "2026-09-20T09:41:07+00:00",
        "is_present": False,
    }
    fake_db.tables["attendance_logs"].append(log)

    dbmod.update_attendance_status(173, True, teacher_id=TEACHER)

    assert log["is_present"] is True


def test_pagination_validates_and_caps(monkeypatch, fake_db):
    monkeypatch.setattr(dbmod, "supabase", fake_db)
    with pytest.raises(ValueError):
        dbmod.get_all_students(limit=1001)
    with pytest.raises(ValueError):
        dbmod.get_all_students(limit=10, offset=-1)
    assert len(dbmod.get_all_students(limit=1, offset=0)) == 1
    assert dbmod.get_all_students(limit=10, offset=10) == []


def test_save_attendance_is_one_all_or_nothing_call(monkeypatch, fake_db):
    monkeypatch.setattr(dbmod, "supabase", fake_db)
    records = [{"student_id": STUDENT, "is_present": True, "subject_id": SUBJECT}]
    for error, args in (
        (PermissionError, (SUBJECT, OTHER_TEACHER, "face", records)),
        (ValueError, (SUBJECT, TEACHER, "telepathy", records)),
        (ValueError, (SUBJECT, TEACHER, "face", [])),  # would mark everyone absent
    ):
        with pytest.raises(error):
            dbmod.save_attendance_session(*args)
    assert fake_db.last_rpc is None

    fake_db.rpc_data["save_attendance_session"] = {"session_id": "s-1"}
    assert dbmod.save_attendance_session(
        SUBJECT, TEACHER, "face", records, session_id="s-1"
    ) == {"session_id": "s-1"}
    assert fake_db.last_rpc == (
        "save_attendance_session",
        {
            "p_subject_id": SUBJECT,
            "p_method": "face",
            "p_records": [{"student_id": STUDENT, "is_present": True, "confidence": None}],
            "p_session_id": "s-1",
        },
    )
    # No separate writes that could half succeed.
    assert not fake_db.tables["attendance_sessions"] and not fake_db.tables["attendance_logs"]


def test_student_attendance_pages_newest_first(monkeypatch, fake_db):
    monkeypatch.setattr(dbmod, "supabase", fake_db)
    fake_db.tables["attendance_logs"] = [
        {"id": n, "student_id": STUDENT, "timestamp": f"2026-01-{n:02}"} for n in (2, 3, 1)
    ]
    pages = [dbmod.get_student_attendance(STUDENT, limit=2, offset=n) for n in (0, 2)]
    assert [[row["id"] for row in page] for page in pages] == [[3, 2], [1]]


def test_is_face_registered_checks_every_student_and_template(monkeypatch, fake_db):
    monkeypatch.setattr(dbmod, "supabase", fake_db)

    def face(i):
        return [1.0 if n == i else 0.0 for n in range(128)]

    fake_db.tables["students"] = [
        {"student_id": f"{n:04}", "face_embedding": None} for n in range(1100)
    ] + [
        {"student_id": "2000", "face_embedding": face(1)},
        {"student_id": "2001", "face_embedding": [face(2), [5 * x for x in face(3)]]},
    ]
    assert dbmod.is_face_registered(face(1), 0.38) is True
    assert dbmod.is_face_registered(face(3), 0.38) is True  # second template, not unit length
    assert dbmod.is_face_registered(face(4), 0.38) is False


def test_teacher_registration_waits_and_guards_usernames(monkeypatch, fake_db):
    monkeypatch.setattr(dbmod, "supabase", fake_db)
    fake_db.tables["teachers"] = [
        {"teacher_id": TEACHER, "username": "taken", "auth_user_id": "u-old"}
    ]
    fake_db.tables["teacher_requests"] = []

    def ask(username, user="u-new", email="T@bmsce.ac.in"):
        dbmod.request_teacher_account(
            username, "password", "T", auth_user_id=user, email=email
        )

    ask(" NewOne ")
    row = fake_db.tables["teacher_requests"][0]
    assert (row["username"], row["email"]) == ("newone", "T@bmsce.ac.in")
    assert row["password"].startswith("$argon2id$")
    assert len(fake_db.tables["teachers"]) == 1  # not a teacher until approved
    ask("newone")  # own request can be replaced
    for username, user in (("taken", "u-new"), ("newone", "u-3"), ("other", "u-old")):
        with pytest.raises(ValueError):
            ask(username, user)
    for email in ("t@gmail.com", "t@bmsce.ac.in.evil.com", "t@fakebmsce.ac.in"):
        with pytest.raises(ValueError, match="@bmsce.ac.in"):
            ask("newone", email=email)
