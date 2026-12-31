"""Turn detected student ids into the attendance result dialog."""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Sequence
from uuid import uuid4

import pandas as pd

from src.components.dialog_attend_result import attend_result


logger = logging.getLogger(__name__)


def _student_from_enrollment_node(node: Dict[str, Any]) -> Dict[str, Any]:
    """Enrolled-student rows may be nested (``{"students": {...}}``) or flat."""
    nested = node.get("students")
    if isinstance(nested, dict):
        return nested
    return node


def present_attendance_result(enrolled_stud: List[Dict[str, Any]],
                              all_detected_ids: Dict[Any, List[str]],
                              selected_sub_id: str, selected_label: str,
                              failed_photos: Sequence[int] = ()) -> None:
    """Build present/absent rows from detected ids and open the result dialog.

    ``all_detected_ids`` maps student id -> list of sources
    (e.g. ``["Photo 1"]``); ``failed_photos`` holds the numbers of photos that
    could not be read.
    """
    res_rows, attend_logs = [], []
    for node in enrolled_stud:
        stud = _student_from_enrollment_node(node)
        if not stud:
            continue
        sid = stud.get("student_id") or node.get("student_id")
        if sid is None:
            logger.warning("Skipping attendance result without a student ID")
            continue
        sources = all_detected_ids.get(sid, []) or all_detected_ids.get(str(sid), [])
        is_present = len(sources) > 0

        res_rows.append({
            "Name": stud.get("name") or node.get("name") or "Unknown",
            "USN": stud.get("usn") or node.get("usn") or "—",
            "ID": sid,
            "Source": ", ".join(sources) if is_present else "-",
            "Status": "✅ Present" if is_present else "❌ Absent"
        })
        attend_logs.append({
            "student_id": sid,
            "subject_id": selected_sub_id,
            "is_present": is_present
        })
    attend_result(
        pd.DataFrame(res_rows),
        attend_logs,
        subject_name=selected_label,
        session_id=str(uuid4()),
        failed_photos=failed_photos,
    )


