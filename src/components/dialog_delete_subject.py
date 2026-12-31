import html
import logging

import streamlit as st

from src.database.rest_db import delete_subject_transactional
from src.components.dialog_utils import dialog_banner, note

logger = logging.getLogger(__name__)


@st.dialog("Delete Subject", width="medium")
def confirm_delete_subject(sub_id, sub_name, sub_code, teacher_id):
    """Delete a subject; the database checks that ``teacher_id`` owns it."""
    dialog_banner("Delete subject", subtitle="This cannot be undone.", theme="pink")
    note(
        '<p class="sa-note__title">'
        + html.escape(str(sub_name))
        + ' <span class="sa-badge">'
        + html.escape(str(sub_code))
        + "</span></p>"
        "<p>Deleting it also removes every <b>attendance record</b> and <b>enrollment</b> "
        "for this subject.</p>",
        "bad",
    )

    col1, col2 = st.columns(2)
    with col1:
        if st.button("Cancel", width="stretch", key="delete_cancel"):
            st.rerun()
    with col2:
        if st.button("Yes, Delete", type="secondary", width="stretch", key="delete_confirm"):
            try:
                delete_subject_transactional(sub_id, teacher_id=teacher_id)
                st.toast(f"'{sub_name}' deleted successfully.")
                st.rerun()
            except Exception:
                logger.exception("Failed to delete subject")
                st.error("Failed to delete the subject. Please try again.")
