"""Teacher screen — Phase 0.

All data access goes through ``src.database.db`` functions (with
``limit``/``offset`` pagination) — never directly through Supabase, and
never with ``select('*')`` from this file. Ownership-sensitive calls
receive ``teacher_id`` so the db layer can enforce ownership. Raw
exceptions / DB details are logged, never shown in the UI.
"""

import html
import logging
from typing import Any, Dict

import streamlit as st
import pandas as pd

from src.ui.base_layout import style_bg_dashboard, style_base_layout
from src.components.header import header_dashboard, theme_toggle
from src.components.footer import footer_dashboard
from src.database.rest_db import (
    get_teacher_subjects,
)

# Phase 1 collaborators. Imported defensively like the Phase 0 ones:
# a missing collaborator degrades to a generic UI message, not a crash
# or a direct-Supabase fallback.
try:
    from src.database.rest_db import (
        teacher_login_with_rehash,
        update_teacher_password_hash,
        get_attendance_records,
        count_attendance_for_teacher,
        get_session_counts,
        get_teacher_attendance_totals,
        get_teacher_subject_attendance_roster,
        iter_attendance_csv,
        delete_attendance_session,
    )
except ImportError:  # pragma: no cover
    teacher_login_with_rehash = None  # type: ignore[assignment]
    update_teacher_password_hash = None  # type: ignore[assignment]
    get_attendance_records = None  # type: ignore[assignment]
    count_attendance_for_teacher = None  # type: ignore[assignment]
    get_session_counts = None  # type: ignore[assignment]
    get_teacher_attendance_totals = None  # type: ignore[assignment]
    get_teacher_subject_attendance_roster = None  # type: ignore[assignment]
    iter_attendance_csv = None  # type: ignore[assignment]
    delete_attendance_session = None  # type: ignore[assignment]

try:
    from src.database.auth import hash_password
except ImportError:  # pragma: no cover
    hash_password = None  # type: ignore[assignment]

try:
    from src.database.auth_session import (
        SupabaseNonceMismatchError,
        require_google_login,
        require_supabase_auth,
        clear_session_on_logout,
    )
except ImportError:  # pragma: no cover
    require_google_login = None  # type: ignore[assignment]
    require_supabase_auth = None  # type: ignore[assignment]
    clear_session_on_logout = None  # type: ignore[assignment]
    SupabaseNonceMismatchError = RuntimeError  # type: ignore[assignment,misc]

try:
    from src.database.teacher_mfa import require_teacher_mfa
except ImportError:  # pragma: no cover
    require_teacher_mfa = None  # type: ignore[assignment]

# Phase 1: one shared ISO-parsing helper (never crashes on bad input).
from src.database.timeutil import format_iso_timestamp

# Phase 1: structured server-side error logging with correlation IDs.
from src.components.dialog_create_subject import create_subject_dialog
from src.components.subject_card import subject_card
from src.components.dialog_share_subject import share_subject
from src.components.dialog_add_photo import add_photos_dialog
from src.pipelines.face_pipeline import predict_attendance_batch
from src.screen.teacher_jobs import present_attendance_result
from src.components.dialog_voice_attend import voice_attendance
from src.components.dialog_delete_subject import confirm_delete_subject
from src.components.dialog_delete_attendance_session import confirm_delete_attendance_session
from src.components.dialog_session_detail import session_detail_dialog

try:
    from src.database.rest_db import get_student_for_login
except ImportError:  # pragma: no cover
    get_student_for_login = None  # type: ignore[assignment]

try:
    from src.database.roster import parse_roster_csv
except ImportError:  # pragma: no cover - roster module has not landed yet
    parse_roster_csv = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

# Page sizes for the paginated db functions.
SUBJECTS_PAGE_SIZE = 100
ENROLLED_PAGE_SIZE = 500
RECORDS_PAGE_SIZE = 200
ROSTER_PAGE_SIZE = 100


def _paginated(fn, *args, limit: int, offset: int = 0, **kwargs):
    """Call a db function with limit/offset; fall back to the unpaginated
    signature only if the db layer has not landed the paginated form yet."""
    try:
        return fn(*args, limit=limit, offset=offset, **kwargs)
    except TypeError:
        logger.warning("%s has no limit/offset parameters yet", getattr(fn, "__name__", fn))
        return fn(*args, **kwargs)


def _student_from_enrollment_node(node: Dict[str, Any]) -> Dict[str, Any]:
    """Enrolled-student rows may be nested (``{"students": {...}}``) or flat."""
    nested = node.get("students")
    if isinstance(nested, dict):
        return nested
    return node


def teacher_screen():
    # Phase 1 Google-first (Option A): Google sign-in precedes any
    # teacher username/password step. Without a Google session this
    # redirects to st.login and stops; the screen body never runs
    # logged-out.
    if require_google_login is None:
        logger.error("require_google_login is unavailable; refusing teacher screen")
        st.error("Sign-in is unavailable right now. Please try again later.")
        return
    require_google_login()
    if require_supabase_auth is None:
        st.error("Database sign-in is unavailable right now. Please try again later.")
        return
    try:
        require_supabase_auth()
    except SupabaseNonceMismatchError as exc:
        logger.exception("Could not establish the Supabase teacher session")
        st.error(str(exc))
        return
    except Exception:
        logger.exception("Could not establish the Supabase teacher session")
        st.error(
            "Could not connect your Google sign-in to the attendance database. "
            "Please check the Streamlit token settings and sign in again."
        )
        return

    style_bg_dashboard()
    style_base_layout()

    if require_teacher_mfa is None or not require_teacher_mfa():
        return

    if "teacher_data" in st.session_state:
        teacher_dashboard()
    elif (
        "teacher_login_type" not in st.session_state
        or st.session_state.teacher_login_type == "login"
    ):
        teacher_scrn_login()
    elif st.session_state.teacher_login_type == "register":
        teacher_scrn_register()


def teacher_dashboard():
    header_dashboard()
    st.space()

    if "current_teacher_tab" not in st.session_state:
        st.session_state.current_teacher_tab = "take_attendance"

    teacher_navigation()
    if st.session_state.current_teacher_tab == "take_attendance":
        take_attendance()
    elif st.session_state.current_teacher_tab == "manage_subjects":
        manage_subjects()
    elif st.session_state.current_teacher_tab == "attendance_records":
        attendance_records()

    footer_dashboard()


def teacher_navigation():
    """Render sidebar navigation controls."""
    tabs = (
        ("take_attendance", "Take Attendance", ":material/ar_on_you:"),
        ("manage_subjects", "Manage Subjects", ":material/book_ribbon:"),
        ("attendance_records", "Attendance Records", ":material/cards_stack:"),
    )
    data = st.session_state.teacher_data

    with st.sidebar:
        st.html(
            '<div style="padding:.2rem 0 .4rem;">'
            '<p class="sa-kicker">Teacher</p>'
            '<p style="font-family:\'Source Serif 4\',Georgia,serif;font-size:1.15rem;font-weight:600;margin:.2rem 0 0;">'
            f'{html.escape(str(data.get("name", "Teacher")))}</p>'
            "</div>"
        )
        st.divider()
        st.caption("NAVIGATION")
        for tab_id, label, icon in tabs:
            if st.button(
                label,
                key=f"teacher_nav_{tab_id}",
                type="primary" if st.session_state.current_teacher_tab == tab_id else "tertiary",
                icon=icon,
                width="stretch",
            ):
                st.session_state.current_teacher_tab = tab_id
                st.rerun()
        st.divider()
        st.caption("ACCOUNT")
        if st.button(
            "Logout",
            type="secondary",
            icon=":material/logout:",
            width="stretch",
            key="sidebar_logout",
        ):
            # Phase 1: clear EVERY namespaced session key on logout, not
            # just the handful this used to pop (audit 39).
            if clear_session_on_logout is not None:
                clear_session_on_logout()
            else:
                st.session_state.is_logged_in = False
                st.session_state.pop("teacher_data", None)
                st.session_state.pop("current_teacher_tab", None)
                st.session_state.pop("attendance_images", None)
                st.session_state.pop("last_saved_attendance", None)
                st.session_state["login_type"] = None
            st.rerun()
        theme_toggle("sidebar_teacher")


def take_attendance():
    teacher_id = st.session_state.teacher_data["teacher_id"]
    st.html(
        '<div class="sa-page-head">'
        '<p class="sa-kicker sa-kicker--accent">Take attendance</p>'
        "<h1>Mark today's class</h1>"
        '<p class="sa-lead">Pick the subject, add one or more photos of the room, then let '
        "SmartClass match faces to the enrolled list. You review the result before it is saved.</p>"
        "</div>"
    )

    if "attendance_images" not in st.session_state:
        st.session_state.attendance_images = []

    # Display notification if attendance was recently saved
    if st.session_state.get("last_saved_attendance"):
        last_rec = st.session_state.last_saved_attendance
        with st.container(border=True):
            b_col1, b_col2 = st.columns([3, 1], vertical_alignment="center")
            with b_col1:
                st.success(
                    f"**Attendance saved** for "
                        f"**{html.escape(str(last_rec.get('subject_name', 'Subject')))}**: "
                    f"{last_rec.get('present', 0)} of {last_rec.get('total', 0)} present at"
                        f" {html.escape(str(last_rec.get('time', '')))}."
                )
            with b_col2:
                if st.button(
                    "View records",
                    type="secondary",
                    width="stretch",
                    icon=":material/table_view:",
                    key="btn_view_saved_rec",
                ):
                    st.session_state.current_teacher_tab = "attendance_records"
                    st.session_state.last_saved_attendance = None
                    st.rerun()

    try:
        subjects = _paginated(get_teacher_subjects, teacher_id, limit=SUBJECTS_PAGE_SIZE, offset=0)
    except Exception:
        logger.exception("Failed to load teacher subjects")
        st.error("Could not load your subjects. Please try again.")
        return
    if not subjects:
        st.warning("No subjects yet. Open Manage Subjects to create your first course.")
        return

    sub_opts = {f"{s['name']} ({s['subject_code']})": s["subject_id"] for s in subjects}
    with st.container(border=True):
        st.caption("STEP 1 · SUBJECT")
        col1, col2 = st.columns([3, 1], vertical_alignment="bottom")
        with col1:
            selected_label = st.selectbox(
                "Choose a Subject", options=list(sub_opts.keys()), key="select_attendance_sub"
            )
        with col2:
            if st.button(
                "Add Photos",
                type="primary",
                width="stretch",
                icon=":material/add_a_photo:",
                key="btn_open_add_photo",
            ):
                add_photos_dialog()

    selected_sub_id = sub_opts[selected_label]

    if st.session_state.attendance_images:
        with st.container(border=True):
            st.caption(
                f"STEP 2 · PHOTOS · {len(st.session_state.attendance_images)} ADDED"
            )
            gallery_cols = st.columns(4)
            for idx, img in enumerate(st.session_state.attendance_images):
                with gallery_cols[idx % 4]:
                    st.image(img, width="stretch")
                    if st.button(
                        "Remove",
                        key=f"btn_remove_ws_img_{idx}",
                        width="stretch",
                        type="tertiary",
                        icon=":material/close:",
                    ):
                        st.session_state.attendance_images.pop(idx)
                        st.rerun()
    else:
        with st.container(border=True):
            st.caption("STEP 2 · PHOTOS")
            st.html(
                '<div class="sa-empty" style="margin:0;">'
                '<p class="sa-empty__title">No photos added yet</p>'
                '<p class="sa-empty__text">Use <b>Add photos</b> above to upload pictures of the '
                "room or take them with your camera. Two or three angles catch more faces.</p>"
                "</div>"
            )

    has_photos = bool(st.session_state.attendance_images)

    with st.container(border=True):
        st.caption("STEP 3 · MARK ATTENDANCE")
        st.html(
            '<p class="sa-lead" style="margin:0 0 .6rem;">Match the photos above, or take a '
            "spoken roll call instead.</p>"
        )

        c1, c2, c3 = st.columns([1, 1.35, 1.35])
        with c1:
            if st.button(
                "Clear Photos",
                type="secondary",
                disabled=not has_photos,
                icon=":material/delete:",
                width="stretch",
                key="btn_clear_photos",
            ):
                st.session_state.attendance_images = []
                st.rerun()
        with c2:
            if st.button(
                "Analyze Faces",
                type="primary",
                disabled=not has_photos,
                icon=":material/face:",
                width="stretch",
                key="btn_analyze_faces",
            ):
                with st.spinner("Matching faces to the class list..."):
                    if get_teacher_subject_attendance_roster is None:
                        logger.error("Teacher-safe attendance roster is unavailable")
                        st.error("Could not load enrolled students. Please try again.")
                    else:
                        try:
                            enrolled_stud = _paginated(
                                get_teacher_subject_attendance_roster,
                                selected_sub_id,
                                limit=ENROLLED_PAGE_SIZE,
                                offset=0,
                            )
                        except Exception:
                            logger.exception("Failed to load enrolled students")
                            st.error("Could not load enrolled students. Please try again.")
                            enrolled_stud = None
                        if enrolled_stud is not None:
                            if not enrolled_stud:
                                st.warning("No students are enrolled in this subject yet.")
                            else:
                                enrolled_sids = []
                                for node in enrolled_stud:
                                    stud = _student_from_enrollment_node(node)
                                    sid = stud.get("student_id")
                                    if sid is not None:
                                        enrolled_sids.append(sid)
                                # Students are enrolled with the legacy
                                # 128-D dlib model in students.face_embedding.
                                # The ONNX worker expects 512-D templates from
                                # face_embeddings, which this app does not yet
                                # create. Keep matching on the same model and
                                # stored templates as the working main branch.
                                try:
                                    all_detected_ids = predict_attendance_batch(
                                        st.session_state.attendance_images,
                                        candidate_ids=enrolled_sids,
                                        distance_threshold=0.38,
                                    )
                                except Exception as exc:
                                    logger.exception("Face attendance analysis failed")
                                    if "migrations/007_student_self_enrollment.sql" in str(exc):
                                        st.error(str(exc))
                                    else:
                                        st.error(
                                            "Could not analyze the photos. Check the server logs "
                                            "and try again."
                                        )
                                    all_detected_ids = None
                                if all_detected_ids is not None:
                                    if not all_detected_ids:
                                        st.warning(
                                            "No enrolled students were recognized in these photos. "
                                            "Use a clear, front-facing photo and confirm each "
                                            "student has a saved face profile."
                                        )
                                    present_attendance_result(
                                        enrolled_stud,
                                        all_detected_ids,
                                        selected_sub_id,
                                        selected_label,
                                    )
        with c3:
            if st.button(
                "Voice Attendance",
                type="tertiary",
                width="stretch",
                icon=":material/mic:",
                key="btn_voice_modal",
            ):
                voice_attendance(selected_sub_id)


# Phase 2 split: roster import lives in teacher_roster.py, auth screens
# in teacher_auth.py; re-exported here so existing imports keep working.
from src.screen.teacher_auth import (  # noqa: E402, F401
    _public_teacher_record,
    register_teacher_action,
    teacher_scrn_login,
    teacher_scrn_register,
)
from src.screen.teacher_roster import (  # noqa: E402, F401
    _parse_roster_result,
    _roster_import_ui,
    _row_usn,
)


def manage_subjects():
    teacher_id = st.session_state.teacher_data["teacher_id"]
    col1, col2 = st.columns([2, 1], vertical_alignment="bottom")
    with col1:
        st.html(
            '<div class="sa-page-head" style="margin-bottom:0;">'
            '<p class="sa-kicker sa-kicker--accent">Subjects</p>'
            "<h1>Your subjects</h1>"
            '<p class="sa-lead">Share a subject&rsquo;s join code with students so they can enroll '
            "themselves, or import a roster as CSV.</p></div>"
        )
    with col2:
        if st.button(
            "Create New Subject",
            type="primary",
            icon=":material/add_circle:",
            width="stretch",
            key="btn_create_sub",
        ):
            create_subject_dialog(teacher_id)

    try:
        subjects = _paginated(get_teacher_subjects, teacher_id, limit=SUBJECTS_PAGE_SIZE, offset=0)
    except Exception:
        logger.exception("Failed to load teacher subjects")
        st.error("Could not load your subjects. Please try again.")
        return
    if not subjects:
        st.info("No subjects created yet. Click 'Create New Subject' to begin!")
        return

    _roster_import_ui(teacher_id, subjects)

    for i, sub in enumerate(subjects):
        stats = [
            ("", "Students", sub.get("total_students", 0)),
            ("", "Classes", sub.get("total_classes", 0)),
        ]

        def make_footer(bound_sub=sub, idx=i):
            def footer():
                col_share, col_delete = st.container(
                    key=f"sa_actions_sub_{bound_sub['subject_id']}"
                ).columns(2)
                with col_share:
                    if st.button(
                        "Share Code",
                        key=f"share_{bound_sub['subject_code']}_{idx}",
                        icon=":material/share:",
                        width="stretch",
                    ):
                        # Share the separate join_code, not the subject_code.
                        share_subject(
                            bound_sub["name"],
                            bound_sub["subject_code"],
                            join_code=bound_sub.get("join_code"),
                            subject_id=bound_sub.get("subject_id"),
                        )
                with col_delete:
                    if st.button(
                        "Delete Subject",
                        key=f"delete_{bound_sub['subject_id']}_{idx}",
                        icon=":material/delete_forever:",
                        type="secondary",
                        width="stretch",
                    ):
                        confirm_delete_subject(
                            bound_sub["subject_id"],
                            bound_sub["name"],
                            bound_sub["subject_code"],
                            teacher_id=teacher_id,
                        )

            return footer

        subject_card(
            name=sub["name"],
            code=sub["subject_code"],
            section=sub["section"],
            stats=stats,
            footer_callback=make_footer(),
        )


@st.dialog("Course Roster & Attendance", width="large")
def subject_roster_attendance_dialog(subject_id: str, subject_name: str) -> None:
    st.subheader(f"{subject_name} — Enrolled Students")
    if get_teacher_subject_attendance_roster is None:
        st.error("The course roster is unavailable. Please try again later.")
        return

    roster = []
    offset = 0
    try:
        while True:
            page = get_teacher_subject_attendance_roster(
                subject_id, limit=ROSTER_PAGE_SIZE, offset=offset
            )
            roster.extend(page)
            if len(page) < ROSTER_PAGE_SIZE:
                break
            offset += ROSTER_PAGE_SIZE
    except Exception:
        logger.exception("Failed to load subject roster and attendance")
        st.error("Could not load the course roster. Ensure database migration 007 is applied.")
        return

    if not roster:
        st.info("No students are enrolled in this course yet.")
        return

    st.caption(f"{len(roster)} enrolled student(s)")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Student": student["name"],
                    "USN": student["usn"],
                    "Present / Classes": (
                        f"{student['present_classes']} / {student['total_classes']}"
                    ),
                    "Attendance %": (
                        "—"
                        if student["attendance_pct"] is None
                        else f"{student['attendance_pct']:.2f}%"
                    ),
                }
                for student in roster
            ]
        ),
        hide_index=True,
        width="stretch",
    )


@st.fragment
def _session_cards(summary, teacher_id):
    """One card per saved session, with its present/absent/enrolled/delete actions.

    A fragment: clicking a card button reruns only this list with the rows the
    page already loaded, so a dialog opens without re-querying every count.
    The dialogs call st.rerun() after a change, which refreshes the whole page.
    """
    for _, row in summary.iterrows():
        present = int(row["Present_Count"])
        total = int(row["Total_Count"])
        absent = total - present
        pct = round(present / total * 100) if total else 0
        raw_session_id = row["session_id"]
        session_id = None if pd.isna(raw_session_id) else str(raw_session_id)
        session_key = session_id or str(row["ts_group"] or "unknown")

        # Same 75% / 40% thresholds as subject_card and the student view.
        tone = "ok" if pct >= 75 else "warn" if pct >= 40 else "bad"
        subject_name = html.escape(str(row["Subject"]))
        subject_code = html.escape(str(row["Subject Code"]))
        time_label = html.escape(str(row["Time"]))
        card_html = (
            '<div class="sa-card sa-card--bare">'
            '<div class="sa-card__head"><div>'
            f'<p class="sa-card__title">{subject_name}</p>'
            f'<div class="sa-card__meta"><span class="sa-badge">{subject_code}</span>'
            f"<span>{time_label}</span></div></div>"
            f'<span class="sa-pct sa-tone-{tone}">{pct}%</span></div>'
            f'<div class="sa-meter"><span class="sa-fill-{tone}" style="width:{pct}%;"></span></div>'
            "</div>"
        )
        with st.container(border=True):
            st.html(card_html)

            with st.container(key=f"sa_actions_{row['subject_id']}_{session_key}"):
                b1, b2, b3, b4 = st.columns(4)
                with b1:
                    if st.button(
                        f"{present} present",
                        key=f"pres_{row['subject_id']}_{session_key}",
                        icon=":material/check_circle:",
                        width="stretch",
                    ):
                        session_detail_dialog(
                            int(row["subject_id"])
                            if str(row["subject_id"]).isdigit()
                            else row["subject_id"],
                            row["raw_timestamp"],
                            str(row["Subject"]),
                            "present",
                            teacher_id=teacher_id,
                        )
                with b2:
                    if st.button(
                        f"{absent} absent",
                        icon=":material/cancel:",
                        width="stretch",
                        key=f"abs_{row['subject_id']}_{session_key}",
                        type="secondary",
                    ):
                        session_detail_dialog(
                            int(row["subject_id"])
                            if str(row["subject_id"]).isdigit()
                            else row["subject_id"],
                            row["raw_timestamp"],
                            str(row["Subject"]),
                            "absent",
                            teacher_id=teacher_id,
                        )
                with b3:
                    if st.button(
                        f"{total} enrolled",
                        icon=":material/group:",
                        key=f"tot_{row['subject_id']}_{session_key}",
                        type="secondary",
                        width="stretch",
                    ):
                        subject_roster_attendance_dialog(
                            str(row["subject_id"]), str(row["Subject"])
                        )
                with b4:
                    if not session_id or delete_attendance_session is None:
                        st.button(
                            "Delete session",
                            disabled=True,
                            width="stretch",
                            help=(
                                "This session cannot be deleted because its session ID is unavailable."
                                if not session_id
                                else "Session deletion is unavailable right now."
                            ),
                            key=f"delete_session_unavailable_{row['subject_id']}_{session_key}",
                        )
                    elif st.button(
                        "Delete session",
                        icon=":material/delete:",
                        type="secondary",
                        width="stretch",
                        key=f"delete_session_{row['subject_id']}_{session_key}",
                    ):
                        confirm_delete_attendance_session(
                            str(session_id),
                            str(row["Subject"]),
                            str(row["Time"]),
                            teacher_id,
                        )


def attendance_records():
    """Attendance Records — Phase 1: paginated, filterable, CSV export.

    Records are loaded ONE page at a time, filtered server-side
    by subject; the totals in the tiles come from SQL
    counts (``count_attendance_for_teacher`` / ``get_session_counts``),
    never from loading every row (Phase 0 audit 9, 23, 24, 50).
    Percentages are rounded, not truncated (audit 50). Timestamps are
    parsed with the shared helper, never an unguarded fromisoformat
    (audit 30). All dynamic strings in the HTML below go through
    ``html.escape`` (audit 40).
    """
    teacher_id = st.session_state.teacher_data["teacher_id"]

    if get_attendance_records is None or count_attendance_for_teacher is None:
        logger.error("Phase 1 records helpers are unavailable")
        st.error("Could not load attendance records. Please try again.")
        return
    try:
        subjects = _paginated(get_teacher_subjects, teacher_id, limit=SUBJECTS_PAGE_SIZE, offset=0)
    except Exception:
        logger.exception("Failed to load teacher subjects")
        st.error("Could not load attendance records. Please try again.")
        return

    st.html(
        '<div class="sa-page-head">'
        '<p class="sa-kicker sa-kicker--accent">Records</p>'
        "<h1>Attendance records</h1>"
        '<p class="sa-lead">Every saved session, newest first. Open Present or Absent to '
        "review or correct a session. Delete session removes that class and its records "
        "for every student.</p>"
        "</div>"
    )

    # --- Filters (namespaced keys so logout clears them) ------------------
    subject_labels = {"All subjects": None}
    for s in subjects or []:
        subject_labels[f"{s.get('name', 'Subject')} ({s.get('subject_code', '')})"] = s.get(
            "subject_id"
        )
    subject_label = st.selectbox(
        "Subject",
        options=list(subject_labels.keys()),
        key="smartclass_records_subject",
    )
    subject_filter = subject_labels.get(subject_label)

    # --- Totals from SQL counts (not from loaded rows) --------------------
    # One RPC (migration 013) instead of 2 counts + 1 call per subject.
    try:
        totals = get_teacher_attendance_totals(teacher_id, subject_id=subject_filter)
        total_logs = totals["total_logs"]
        total_present = totals["total_present"]
        total_sessions = totals["total_sessions"]
    except Exception:
        # shortcut: until migrations/013 is applied this costs one failed call
        # plus the old counts; delete this branch once 013 is applied everywhere.
        logger.warning(
            "teacher_attendance_totals unavailable (apply migrations/013); "
            "using separate counts",
            exc_info=True,
        )
        try:
            total_logs = count_attendance_for_teacher(teacher_id, subject_id=subject_filter)
            total_present = count_attendance_for_teacher(
                teacher_id, subject_id=subject_filter, is_present=True
            )
        except Exception:
            logger.exception("Failed to count attendance records")
            st.error("Could not load attendance records. Please try again.")
            return
        total_sessions = 0
        if get_session_counts is not None:
            scoped_subjects = [
                s
                for s in (subjects or [])
                if subject_filter is None or s.get("subject_id") == subject_filter
            ]
            for s in scoped_subjects:
                try:
                    total_sessions += int(get_session_counts(s["subject_id"]).get("total_classes", 0))
                except Exception:
                    logger.exception("Session count failed for subject %s", s.get("subject_id"))
    avg_pct = round(total_present / total_logs * 100) if total_logs else 0

    if total_logs == 0:
        st.html(
            '<div class="sa-empty">'
            '<p class="sa-empty__title">No sessions saved yet</p>'
            '<p class="sa-empty__text">Take attendance in a class and the session will be listed '
            "here.</p></div>"
        )
        return

    # --- One page of records, newest first --------------------------------
    total_pages = max(1, -(-total_logs // RECORDS_PAGE_SIZE))
    page = int(st.session_state.get("smartclass_records_page", 0) or 0)
    page = max(0, min(page, total_pages - 1))
    try:
        records = get_attendance_records(
            teacher_id,
            subject_id=subject_filter,
            limit=RECORDS_PAGE_SIZE,
            offset=page * RECORDS_PAGE_SIZE,
        )
    except Exception:
        logger.exception("Failed to load attendance records")
        st.error("Could not load attendance records. Please try again.")
        return

    # --- CSV export, built only when asked for (DB pages streamed; see
    # db.iter_attendance_csv). Building it on every page load cost a database
    # round trip per page of records. The download button lives for this run
    # only, so it never offers a stale file.
    if iter_attendance_csv is not None and st.button(
        "Export CSV", icon=":material/download:", key="btn_export_records_csv"
    ):
        try:
            csv_text = "".join(iter_attendance_csv(teacher_id, subject_id=subject_filter))
        except Exception:
            # Export is a convenience, not the page: log, tell the user, continue.
            logger.exception("Attendance CSV export failed")
            st.error("Could not build the CSV export. Please try again.")
        else:
            st.download_button(
                "Download attendance_records.csv",
                data=csv_text,
                file_name="attendance_records.csv",
                mime="text/csv",
                icon=":material/download:",
                type="primary",
                on_click="ignore",
                key="btn_download_records_csv",
            )

    # Session cards below group THIS page's records by session.
    data = []
    for r in records:
        ts = r.get("timestamp")
        sub_info = r.get("subjects") or {}
        data.append(
            {
                "raw_timestamp": ts,
                "ts_group": ts.split(".")[0] if ts else None,
                "session_id": r.get("session_id"),
                "Time": format_iso_timestamp(ts),
                "Subject": sub_info.get("name", "Unknown"),
                "Subject Code": sub_info.get("subject_code", "N/A"),
                "subject_id": r.get("subject_id"),
                "is_present": bool(r.get("is_present", False)),
            }
        )

    df = pd.DataFrame(data)
    summary = (
        df.groupby(
            [
                "session_id",
                "raw_timestamp",
                "ts_group",
                "Time",
                "Subject",
                "Subject Code",
                "subject_id",
            ],
            dropna=False,
        )
        .agg(Present_Count=("is_present", "sum"), Total_Count=("is_present", "count"))
        .reset_index()
        .sort_values("raw_timestamp", ascending=False)
    )

    tiles = (
        ("", total_sessions, "Sessions"),
        ("", total_logs, "Entries logged"),
        ("sa-stat--ok", total_present, "Marked present"),
        ("", f"{avg_pct}%", "Average attendance"),
    )
    st.html(
        '<div class="sa-stats">'
        + "".join(
            f'<div class="sa-stat {cls}"><div class="sa-stat__value">{val}</div>'
            f'<div class="sa-stat__label">{lbl}</div></div>'
            for cls, val, lbl in tiles
        )
        + "</div>"
    )

    _session_cards(summary, teacher_id)

    # --- Pagination controls (Phase 1) --------------------------------------
    p_col1, p_col2, p_col3 = st.columns([1, 2, 1])
    with p_col1:
        if st.button("← Previous", disabled=page == 0, key="btn_records_prev"):
            st.session_state["smartclass_records_page"] = page - 1
            st.rerun()
    with p_col2:
        st.caption(f"Page {page + 1} of {total_pages} • {total_logs} record(s)")
    with p_col3:
        if st.button("Next →", disabled=page + 1 >= total_pages, key="btn_records_next"):
            st.session_state["smartclass_records_page"] = page + 1
            st.rerun()
