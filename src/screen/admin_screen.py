"""Admin analytics: school-wide totals. The API decides who is an admin."""

import logging

import altair as alt
import pandas as pd
import streamlit as st

from src.components.dialog_utils import stats_strip
from src.components.header import portal_topbar
from src.database.auth_session import (
    require_google_login,
    require_supabase_auth,
    switch_account_button,
)
from src.database.teacher_mfa import require_teacher_mfa
from src.ui.base_layout import style_base_layout, style_bg_dashboard
from src.ui.data_api import (
    DataApiError,
    admin_analytics,
    approve_teacher,
    find_student,
    reject_teacher,
    remove_student,
    teacher_requests,
)
from src.ui.theme import is_dark_theme, theme_palette

logger = logging.getLogger(__name__)


def _weekly_chart(weekly: pd.DataFrame) -> alt.Chart:
    colors = theme_palette(is_dark_theme())
    # The dark accent is too light for a chart mark on the dark surface.
    line = "#b8860b" if is_dark_theme() else colors["accent"]
    chart = (
        alt.Chart(weekly)
        .mark_line(strokeWidth=2, color=line, point=alt.OverlayMarkDef(size=70, color=line))
        .encode(
            x=alt.X(
                "week:O",
                title=None,
                sort=None,
                axis=alt.Axis(labelAngle=0, labelOverlap=True),
            ),
            y=alt.Y(
                "pct:Q",
                title="Attendance %",
                scale=alt.Scale(domain=[0, 100]),
                axis=alt.Axis(values=[0, 25, 50, 75, 100]),
            ),
            tooltip=[
                alt.Tooltip("week:O", title="Week of"),
                alt.Tooltip("pct:Q", title="Attendance %"),
                alt.Tooltip("classes:Q", title="Classes"),
            ],
        )
    )
    return (
        chart.properties(
            height=280,
            background=colors["surface"],
            # Streamlit's chart code writes to this object; a plain number crashes it.
            padding={"left": 16, "right": 16, "top": 16, "bottom": 16},
        )
        .configure_view(strokeWidth=0)
        .configure_axis(
            labelColor=colors["muted"],
            titleColor=colors["muted"],
            gridColor=colors["line"],
            domainColor=colors["line_strong"],
            tickColor=colors["line_strong"],
        )
    )


def _decide(action, request: dict, done: str) -> None:
    try:
        action(request["auth_user_id"])
        st.toast(f"{request['email']} {done}.")
    except DataApiError as exc:
        st.toast(str(exc), icon=":material/error:")


def _teacher_requests(requests: list) -> None:
    st.subheader("Teachers waiting for approval")
    if not requests:
        st.caption("No one is waiting.")
    for request in requests:
        with st.container(border=True):
            who, yes, no = st.columns([4, 1, 1], vertical_alignment="center")
            # st.text: the name is typed by the applicant, so never render it as markup.
            who.text(f"{request['name']} (@{request['username']})\n{request['email']}")
            key, user = request["auth_user_id"], request["username"]
            yes.button(
                "Approve",
                key=f"approve_{key}",
                type="primary",
                width="stretch",
                help=f"Approve @{user}",
                on_click=_decide,
                args=(approve_teacher, request, "approved"),
            )
            no.button(
                "Reject",
                key=f"reject_{key}",
                width="stretch",
                help=f"Reject @{user}",
                on_click=_decide,
                args=(reject_teacher, request, "rejected"),
            )


def _remove(student: dict) -> None:
    try:
        remove_student(student["student_id"])
        st.toast(f"{student['usn']} removed.")
        st.session_state["admin_student_usn"] = ""
    except DataApiError as exc:
        st.toast(str(exc), icon=":material/error:")


def _student_removal() -> None:
    st.subheader("Remove a student profile")
    st.caption(
        "For a profile someone registered with another student's USN. "
        "The right student can register again afterwards."
    )
    usn = st.text_input("USN", placeholder="e.g. 1CS21CS001", key="admin_student_usn")
    if not usn.strip():
        return
    try:
        student = find_student(usn.strip())
    except DataApiError as exc:
        st.error(str(exc))
        return
    with st.container(border=True):
        # st.text: the name is typed by the student, so never render it as markup.
        st.text(
            f"{student['name']} ({student['usn']})\n"
            f"{student['email'] or 'No Google account linked'}\n"
            f"{student['records']} attendance record(s)"
        )
        st.button(
            "Remove profile and its attendance records",
            icon=":material/delete_forever:",
            key="delete_student_profile",
            on_click=_remove,
            args=(student,),
        )


def admin_screen() -> None:
    require_google_login()
    try:
        require_supabase_auth()
    except Exception:
        logger.exception("Could not establish the Supabase admin session")
        st.error("Could not connect your Google sign-in to the database. Please sign in again.")
        return

    style_bg_dashboard()
    style_base_layout()
    with st.container(horizontal=True, vertical_alignment="center"):
        st.text(f"Signed in as {st.user.get('email')}")
        switch_account_button()
    if not require_teacher_mfa():
        return
    if portal_topbar("admin"):
        st.session_state["login_type"] = None
        st.rerun()

    st.html(
        '<div class="sa-page-head">'
        '<p class="sa-kicker sa-kicker--accent">Admin</p>'
        "<h1>Attendance analytics</h1>"
        '<p class="sa-lead">Totals across every teacher and subject.</p></div>'
    )
    try:
        data = admin_analytics()
        requests = teacher_requests()
    except DataApiError as exc:
        st.error(str(exc))
        return

    _teacher_requests(requests)
    _student_removal()

    pct = data["attendance_pct"]
    stats_strip(
        [
            (data["students"], "Students", ""),
            (data["teachers"], "Teachers", ""),
            (data["classes"], "Classes held", ""),
            ("—" if pct is None else f"{pct:.0f}%", "Average attendance", ""),
        ]
    )

    st.subheader("Attendance by week")
    weekly = pd.DataFrame(data["weekly"])
    weekly["week"] = pd.to_datetime(weekly["week"]).dt.strftime("%d %b")
    if weekly["pct"].notna().any():
        st.altair_chart(_weekly_chart(weekly), theme=None, width="stretch")
        with st.expander("Weekly figures"):
            st.dataframe(
                weekly.rename(
                    columns={"week": "Week of", "pct": "Attendance %", "classes": "Classes"}
                ),
                hide_index=True,
                width="stretch",
            )
    else:
        st.info("No attendance was taken in the last 12 weeks.")

    st.subheader("Subjects")
    if not data["subjects"]:
        st.info("No subjects have been created yet.")
        return
    st.dataframe(
        pd.DataFrame(data["subjects"]).rename(
            columns={
                "code": "Code",
                "name": "Subject",
                "section": "Section",
                "teacher": "Teacher",
                "students": "Students",
                "classes": "Classes",
                "attendance_pct": "Attendance %",
                "low_students": "Below 75%",
            }
        ),
        hide_index=True,
        width="stretch",
    )
