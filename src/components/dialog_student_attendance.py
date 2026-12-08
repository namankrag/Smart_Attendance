"""Timestamped attendance history displayed from student subject cards."""

import html
from typing import List, Dict, Any
import streamlit as st

from src.components.dialog_utils import dialog_banner
from src.database.timeutil import parse_iso_timestamp


def _format_timestamp(value: Any) -> str:
    """Format ISO timestamp into a clean localized presentation string.

    Phase 1: uses the shared parser, which never raises on bad input.
    """
    if not value:
        return "Time not recorded"
    parsed = parse_iso_timestamp(value)
    if parsed is None:
        return str(value)
    return parsed.strftime("%d %b %Y • %I:%M %p")


@st.dialog("Attendance History", width="medium")
def student_attendance_history(subject_name: str, logs: List[Dict[str, Any]], status: str) -> None:
    """Render attended or absent session timeline for a student and subject."""
    present = status == "present"
    theme = "teal" if present else "pink"
    label = "Classes attended" if present else "Classes missed"
    dialog_banner(label, subject_name, theme=theme)

    filtered = [log for log in logs if bool(log.get("is_present")) == present]
    filtered.sort(key=lambda log: str(log.get("timestamp") or ""), reverse=True)

    tone = "ok" if present else "bad"

    if not filtered:
        st.info(f"No {status} class records logged for this subject yet.")
        return

    st.caption(f"{len(filtered)} {status.upper()} SESSION{'S' if len(filtered) != 1 else ''}")
    rows = "".join(
        f'<div class="sa-row"><span class="sa-dot sa-fill-{tone}"></span>'
        f'<div class="sa-row__main">{html.escape(_format_timestamp(log.get("timestamp")))}</div>'
        f'<span class="sa-tone-{tone}" style="font-size:.85rem;font-weight:600;">'
        f"{'Present' if present else 'Absent'}</span></div>"
        for log in filtered
    )
    st.html(f'<div class="sa-list">{rows}</div>')
