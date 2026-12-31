import logging

import streamlit as st
from datetime import datetime
from src.components.dialog_utils import dialog_banner, stats_strip
from src.database.logging_utils import log_exception
from src.database.rest_db import save_attendance_session
from src.database.timeutil import LOCAL_TZ

logger = logging.getLogger(__name__)


@st.dialog("Attendance Report", width="large")
def attend_result(df, logs, subject_name: str = "", *, session_id: str, failed_photos=()):
    """Review an attendance run, then save it or discard it.

    ``session_id`` stays the same for every click on Save, so a retry after a
    lost reply cannot count the class twice.
    """
    sub_title = f"Review before saving • {subject_name}" if subject_name else "Review before saving"
    dialog_banner("Attendance Report", subtitle=sub_title, theme="teal")

    if failed_photos:
        names = ", ".join(f"Photo {n}" for n in failed_photos)
        st.warning(
            f"{names} could not be read. Students who are only in "
            f"{'that photo' if len(failed_photos) == 1 else 'those photos'} are listed as absent. "
            "Discard, replace the photo and analyze again, or correct the marks after saving."
        )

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
                    session_id=session_id,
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
                st.error(
                    "Could not save attendance. Press Save and Confirm again; the class "
                    f"will not be counted twice. (Ref: {ref})"
                )
