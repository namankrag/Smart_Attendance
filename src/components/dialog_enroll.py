"""Enroll in a subject by its separate, URL-safe join_code.

The join_code is NOT the human subject_code: subject_code is a display
code (e.g. CS101) that sections can share, while join_code is the
unguessable enrolment secret. Join codes are case-sensitive and are never
upper-cased. Enrollment goes through the authenticated database RPC so
RLS can protect subjects from non-members while still allowing enrollment.
"""

import streamlit as st

from src.database.rest_db import (
    join_subject_by_code,
)
from src.components.dialog_utils import dialog_banner, note
from src.ui.join_codes import validate_join_code as _validate_join_code_v2

def validate_join_code(raw: str) -> str | None:
    """URL-decode and validate a join code. Returns the clean code or None.

    Delegates to ``src.ui.join_codes`` (time-limited v1 codes + legacy
    bare-token codes); kept here so existing imports keep working.
    """
    return _validate_join_code_v2(raw)


@st.dialog("Enroll in Subject", width="medium")
def enroll_dialog():
    dialog_banner(
        "Join a subject", subtitle="Enter the code your teacher shared.", theme="purple"
    )
    note(
        "Ask your teacher for the <b>join code</b>. It is different from the subject code "
        "(such as CS101).",
        "info",
    )

    join_code_input = st.text_input(
        "Join Code", placeholder="e.g. Ab3dEf9GhJkL", key="input_join_code"
    )

    if st.button("Join subject", type="primary", width="stretch", key="btn_enroll_submit"):
        clean_code = validate_join_code(join_code_input or "")
        if not clean_code:
            st.warning("Please enter a valid join code.")
            return
        try:
            subject = join_subject_by_code(clean_code)
        except Exception as exc:
            if "join code not found" in str(exc).lower():
                st.error("Join code not found. Double-check with your teacher.")
                return
            st.error("Could not enroll you. Please try again.")
            return
        if not subject:
            st.error("Join code not found. Double-check with your teacher.")
            return
        st.success(f"Successfully enrolled in {subject.get('name', 'the subject')}!")
        st.rerun()


# Legacy alias
enroll_dilog = enroll_dialog
