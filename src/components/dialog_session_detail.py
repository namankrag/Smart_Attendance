"""Session detail dialog — Phase 0.

Ownership is enforced by passing ``teacher_id`` to
``get_session_details`` / ``update_attendance_status`` (db agent); the
dialog never decides ownership itself. Student names are HTML-escaped
where they are inserted into ``st.html`` markup.
"""

import html
import logging

import streamlit as st

from src.database.rest_db import get_session_details, update_attendance_status
from src.components.dialog_utils import dialog_banner

logger = logging.getLogger(__name__)


def _call_with_teacher_id(fn, *args, teacher_id=None, **kwargs):
    """Call a db function with teacher_id; fall back to the old signature
    only if the db layer has not landed the ownership parameter yet."""
    if teacher_id is None:
        return fn(*args, **kwargs)
    try:
        return fn(*args, teacher_id=teacher_id, **kwargs)
    except TypeError:
        logger.warning("%s has no teacher_id parameter yet", getattr(fn, "__name__", fn))
        return fn(*args, **kwargs)


@st.dialog("Session Details", width="large")
def session_detail_dialog(subject_id, timestamp, subject_name, filter_type, teacher_id=None):
    """
    Show present or absent students for a specific attendance session,
    with a toggle button beside each student.

    Parameters
    ----------
    subject_id : int | str
        Subject whose session we are inspecting (UUID after migration).
    timestamp : str
        Session timestamp (second-precision, e.g. '2025-09-20T10:30:00').
    subject_name : str
        Human-readable subject name shown in the banner.
    filter_type : str
        'present' → show present students with Mark-Absent buttons.
        'absent'  → show absent students with Mark-Present buttons.
    teacher_id : int | str, optional
        Owning teacher, passed to the db layer for ownership checks.
    """
    is_present_view = filter_type == "present"
    theme = "teal" if is_present_view else "pink"
    title = "Present students" if is_present_view else "Absent students"
    dialog_banner(title, subtitle=str(subject_name), theme=theme)

    try:
        details = _call_with_teacher_id(
            get_session_details, subject_id, timestamp, teacher_id=teacher_id
        )
    except Exception:
        logger.exception("Failed to load session details")
        st.error("Could not load session details. Please try again.")
        return

    filtered = [d for d in details if d.get("is_present") == is_present_view]

    # ── Empty state ───────────────────────────────────────────────
    if not filtered:
        lbl = "present" if is_present_view else "absent"
        st.info(f"No {lbl} students for this session.")
        return

    # ── Count badge ───────────────────────────────────────────────
    n = len(filtered)
    tone = "ok" if is_present_view else "bad"
    st.caption(f"{n} STUDENT{'S' if n != 1 else ''}")

    for idx, record in enumerate(filtered):
        student = record.get("students") or {}
        name = student.get("name", "Unknown")
        usn = student.get("usn")
        log_id = record.get("id")

        col1, col2 = st.columns([3, 1], vertical_alignment="center")
        with col1:
            st.html(
                f'<div class="sa-row" style="border:0;padding:.55rem 0;background:transparent;">'
                f'<span class="sa-dot sa-fill-{tone}"></span>'
                f'<div class="sa-row__main">{html.escape(str(name))}'
                + (f'<div class="sa-row__sub">{html.escape(str(usn))}</div>' if usn else "")
                + "</div></div>"
            )
        with col2:
            if is_present_view:
                if st.button(
                    "Mark absent", key=f"mark_absent_{log_id}", type="secondary", width="stretch"
                ):
                    try:
                        _call_with_teacher_id(
                            update_attendance_status, log_id, False, teacher_id=teacher_id
                        )
                    except Exception:
                        logger.exception("Failed to mark student absent")
                        st.error("Could not update attendance. Please try again.")
                    else:
                        st.toast(f"{name} marked absent")
                        st.rerun()
            else:
                if st.button(
                    "Mark present", key=f"mark_present_{log_id}", type="primary", width="stretch"
                ):
                    try:
                        _call_with_teacher_id(
                            update_attendance_status, log_id, True, teacher_id=teacher_id
                        )
                    except Exception:
                        logger.exception("Failed to mark student present")
                        st.error("Could not update attendance. Please try again.")
                    else:
                        st.toast(f"{name} marked present")
                        st.rerun()

        if idx < n - 1:
            st.html('<hr style="margin:2px 0;" />')
