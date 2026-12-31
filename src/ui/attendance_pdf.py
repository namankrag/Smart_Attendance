"""Attendance records as a printable PDF."""

import csv
import io

from fpdf import FPDF

from src.database.timeutil import format_iso_timestamp

_COLUMNS = (("Date", 38), ("Subject", 52), ("USN", 30), ("Student", 50), ("Status", 20))
_ROW = 7


def _latin(text: str) -> str:
    # shortcut: the built-in PDF fonts only cover Latin-1, other scripts print
    # as "?"; bundle a Unicode font if student names need them.
    return text.encode("latin-1", "replace").decode("latin-1")


class _Report(FPDF):
    def __init__(self, subject: str):
        super().__init__()
        self.subject = _latin(subject)
        self.set_title("Attendance records")
        self.set_auto_page_break(True, margin=15)
        self.add_page()

    def row(self, values) -> None:
        for (_, width), value in zip(_COLUMNS, values, strict=True):
            text = _latin(value)
            if self.get_string_width(text) > width - 2:
                while text and self.get_string_width(text + "...") > width - 2:
                    text = text[:-1]
                text += "..."
            self.cell(width, _ROW, text, border="B")
        self.ln()

    def header(self) -> None:
        self.set_font("Helvetica", "B", 14)
        self.cell(0, 9, "Attendance records", new_x="LMARGIN", new_y="NEXT")
        self.set_font("Helvetica", "", 9)
        self.multi_cell(0, 5, self.subject, new_x="LMARGIN", new_y="NEXT")
        self.ln(2)
        self.set_font("Helvetica", "B", 9)
        self.row([name for name, _ in _COLUMNS])
        self.set_font("Helvetica", "", 9)

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Helvetica", "", 8)
        self.cell(0, 8, f"Page {self.page_no()} of {{nb}}", align="R")


def attendance_pdf(csv_text: str, subject: str) -> bytes:
    """Render ``db.iter_attendance_csv`` output, so both exports hold the same rows."""
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    present = sum(r["is_present"] == "True" for r in rows)
    report = _Report(f"{subject} - {len(rows)} records, {present} present")
    for r in rows:
        report.row(
            (
                format_iso_timestamp(r["timestamp"]),
                f"{r['subject_code']} {r['subject_name']}",
                r["student_usn"],
                r["student_name"],
                "Present" if r["is_present"] == "True" else "Absent",
            )
        )
    return bytes(report.output())
