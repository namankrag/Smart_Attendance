import logging

import streamlit as st
from datetime import datetime
from src.components.dialog_utils import dialog_banner, stats_strip
from src.database.logging_utils import log_exception
from src.database.rest_db import save_attendance_session
from src.database.timeutil import LOCAL_TZ

logger = logging.getLogger(__name__)


@st.dialog("Attendance Report", width="large")
def attend_result(df, logs, subject_name: str = ""):
    """Review an attendance run, then save it or discard it."""
    sub_title = f"Review before saving • {subject_name}" if subject_name else "Review before saving"
    dialog_banner("Attendance Report", subtitle=sub_title, theme="teal")

    present = sum(1 for log in logs if log.get("is_present"))
    total = len(logs)
    pct = int(present / total * 100) if total else 0

    stats_strip(
        (
            (present, "Present", "ok"),
            (total - present, "Absent", "bad"),
            (f"{pct}%", "Attendance", ""),
        )
    )
    st.caption("Check each student below. Nothing is saved until you confirm.")

    st.dataframe(df, hide_index=True, width="stretch")

    col1, col2 = st.columns(2)
    with col1:
        if st.button("Discard & Close", width="stretch"):
            # Keep the photos: only "Clear photos" (or a save) removes them.
            st.rerun()
    with col2:
        if st.button("Save and Confirm", type="primary", width="stretch"):
            try:
                saved = save_attendance_session(
                    logs[0]["subject_id"],
                    st.session_state.teacher_data["teacher_id"],
                    "face",
                    logs,
                )
                st.session_state.last_saved_attendance = {
                    "subject_name": subject_name,
                    "present": present,
                    "total": total,
                    "time": datetime.now(LOCAL_TZ).strftime("%I:%M %p"),
                    "session_id": saved["session_id"],
                }
                st.session_state.attendance_images = []
                st.toast("Attendance saved successfully!")
                st.rerun()
            except Exception:
                # Phase 1: structured server-side log with a correlation
                # ID; the UI gets a generic message + the reference,
                # never a stack trace or DB error text (audit 41).
                ref = log_exception(logger, "attendance_save_failed")
                st.error(f"Could not save attendance. Please try again. (Ref: {ref})")
