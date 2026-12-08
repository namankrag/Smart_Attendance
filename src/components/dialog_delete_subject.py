import html
import logging

import streamlit as st

# Phase 3 (audit 51): subject deletion is transactional — the
# delete_subject_tx RPC (migration 005) deletes logs, sessions,
# enrolments and the subject in ONE database transaction. The old
# sequential delete_subject() is kept only for databases where 005
# has not been applied yet.
from src.database.rest_db import delete_subject, delete_subject_transactional
from src.components.dialog_utils import dialog_banner, note

logger = logging.getLogger(__name__)


@st.dialog("Delete Subject", width="medium")
def confirm_delete_subject(sub_id, sub_name, sub_code, teacher_id=None):
    """Delete a subject. ``teacher_id`` is passed to the db layer for an
    ownership check (db agent); deletion must not proceed for a subject
    the teacher does not own."""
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
                if teacher_id is None:
                    delete_subject(sub_id)
                else:
                    try:
                        delete_subject_transactional(sub_id, teacher_id=teacher_id)
                    except TypeError:
                        logger.warning(
                            "delete_subject_transactional has no teacher_id parameter yet"
                        )
                        delete_subject(sub_id, teacher_id=teacher_id)
                st.toast(f"'{sub_name}' deleted successfully.")
                st.rerun()
            except Exception:
                logger.exception("Failed to delete subject")
                st.error("Failed to delete the subject. Please try again.")
