"""Quick enrollment from a join-code deep link (?join-code=...).

Enrols by the separate, URL-safe join_code — never by subject_code.
The code is URL-decoded and format-validated before the authenticated
enrollment RPC runs. There is no preliminary subjects-table lookup because
RLS hides classes from students who are not enrolled yet.

Phase 2.1: the ``?join-code`` query param is cleared as soon as this
dialog opens (audit 31) so the code does not linger in the URL or
re-trigger on refresh; validation (including expiry for v1 codes)
lives in ``src/ui/join_codes.py``.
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


@st.dialog("Quick Enrollment", width="medium")
def auto_enroll(join_code: str):
    # Phase 2.1 (audit 31): clear ?join-code as soon as the dialog
    # opens — before any lookup — so the code never lingers in the URL.
    try:
        st.query_params.clear()
    except Exception:
        pass
    clean_code = validate_join_code(join_code or "")
    if not clean_code:
        dialog_banner(
            "Code not found", subtitle="This join code does not match any subject.", theme="pink"
        )
        st.error("Check the code with your teacher and try again.")
        if st.button("Close", key="btn_close_not_found"):
            st.query_params.clear()
            st.rerun()
        return

    dialog_banner("Join subject", subtitle="You opened a class invitation link.", theme="purple")

    note(
        '<p class="sa-note__title">Your teacher invited you to a subject</p>'
        "<p>Join it to be marked in its classes from today.</p>",
        "info",
    )

    col1, col2 = st.columns(2)
    with col1:
        if st.button("Not now", width="stretch", key="btn_auto_enroll_cancel"):
            st.query_params.clear()
            st.rerun()
    with col2:
        if st.button(
            "Join subject", type="primary", width="stretch", key="btn_auto_enroll_confirm"
        ):
            try:
                subject = join_subject_by_code(clean_code)
            except Exception as exc:
                if "join code not found" in str(exc).lower():
                    st.error("Join code not found. Ask your teacher for a fresh code.")
                    return
                st.error("Could not enroll you. Please try again.")
                return
            if not subject:
                st.error("Join code not found. Ask your teacher for a fresh code.")
                return
            st.success(f"Joined {subject.get('name', 'the class')} successfully!")
            st.query_params.clear()
            st.rerun()
