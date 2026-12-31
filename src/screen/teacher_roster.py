"""Teacher roster import: USN parsing and the CSV import UI.

The preview table is rendered inside an ``@st.fragment`` (see
``src/ui/fragments.py``) so interacting with it reruns only the
fragment.
"""

import logging
from typing import Any, Dict, List

import pandas as pd
import streamlit as st

from src.database.rest_db import enroll_student_by_usn
from src.ui.fragments import records_table_fragment


from src.database.roster import parse_roster_csv

logger = logging.getLogger(__name__)


def subject_label(subject: Dict[str, Any]) -> str:
    """Menu text for a subject. Sections share a name and code, so it names the section."""
    return f"{subject['name']} ({subject['subject_code']}, section {subject['section']})"


def _roster_import_ui(teacher_id: Any, subjects: List[Dict[str, Any]]) -> None:
    """Roster CSV import. Parsing only shows rows/errors; nothing is
    enrolled until the teacher explicitly approves (checkbox, off by
    default) and clicks Import."""
    with st.container(border=True):
        st.subheader("Import Roster (CSV)")
        st.caption(
            "Upload a class roster CSV to enroll students in bulk. "
            "Rows are only shown for review until you approve the import below."
        )
        sub_opts = {subject_label(s): s["subject_id"] for s in subjects}
        sub_codes = {
            subject_label(s): str(s.get("subject_code", "")).strip().upper()
            for s in subjects
        }
        roster_label = st.selectbox(
            "Subject for roster import", options=list(sub_opts.keys()), key="select_roster_sub"
        )
        roster_file = st.file_uploader(
            "Roster CSV",
            type=["csv"],
            key="roster_csv_upload",
            help="CSV with the columns usn, name and subject_code.",
        )
        if roster_file is None:
            return
        try:
            # parse_roster_csv takes bytes/str, not an UploadedFile:
            # pass raw bytes first (live UploadedFile has .getvalue()).
            rows = parse_roster_csv(roster_file.getvalue())
        except UnicodeDecodeError:
            st.error("Save the file as “CSV UTF-8” and upload it again.")
            return
        except ValueError as exc:  # names the row to fix
            st.error(str(exc))
            return
        except Exception:
            logger.exception("Roster CSV parsing failed")
            st.error("Could not parse the roster CSV. Please check the file and try again.")
            return
        st.info(f"Parsed {len(rows)} roster row(s).")
        if rows:
            records_table_fragment(pd.DataFrame(rows).head(10))
            if len(rows) > 10:
                st.caption(f"Showing the first 10 of {len(rows)} rows.")
        approve = st.checkbox(
            "I have reviewed the roster above and approve importing these students",
            value=False,
            key="roster_approve_import",
        )
        if st.button(
            "Import Roster",
            type="primary",
            width="stretch",
            key="btn_import_roster",
            disabled=not approve or not rows,
        ):
            subject_id = sub_opts[roster_label]
            expected_code = sub_codes.get(roster_label, "")
            imported, failed = 0, 0
            for row in rows:
                try:
                    # Roster rows are usn, name, subject_code: a row naming
                    # a different subject must not be enrolled here.
                    if row["subject_code"] != expected_code:
                        failed += 1
                    elif enroll_student_by_usn(subject_id, row["usn"]):
                        imported += 1
                    else:
                        failed += 1
                except Exception:
                    logger.exception("Roster import failed for a row")
                    failed += 1
            # Toasts, because the rerun that updates the counts clears other messages.
            st.toast(f"Imported {imported} student(s) into the subject.")
            if failed:
                st.toast(
                    f"{failed} row(s) could not be imported (unknown USN, another subject, or "
                    "an error). Check the roster and try again.",
                    icon=":material/error:",
                    duration="infinite",
                )
            st.rerun()
