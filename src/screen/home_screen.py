from pathlib import Path

import streamlit as st

from src.components.header import header_home
from src.components.footer import footer_home
from src.ui.base_layout import style_base_layout, style_bg_home
from src.ui.images import image_file

_IMG_DIR = Path(__file__).resolve().parents[2] / "img"

# Sample session drawn in the hero: the product's own result screen,
# rendered as HTML (illustrative rows, not real students).
_SAMPLE_ROWS = (
    ("Aarav Sharma", "1CS21CS004", True),
    ("Kabir Rao", "1CS21CS022", False),
    ("Meera Iyer", "1CS21CS031", True),
)


def _hero_preview() -> str:
    rows = "".join(
        f'<div class="sa-row"><span class="sa-dot {"sa-fill-ok" if present else "sa-fill-bad"}"></span>'
        f'<div class="sa-row__main">{name}<div class="sa-row__sub">{usn}</div></div>'
        f'<span class="{"sa-tone-ok" if present else "sa-tone-bad"}" style="font-size:.85rem;font-weight:600;">'
        f'{"Present" if present else "Absent"}</span></div>'
        for name, usn, present in _SAMPLE_ROWS
    )
    return (
        '<div class="sa-card sa-preview" aria-hidden="true">'
        '<div class="sa-card__head"><div>'
        '<p class="sa-kicker">Session saved · 10:05</p>'
        '<p class="sa-card__title" style="margin-top:.3rem;">Data Structures</p>'
        '<div class="sa-card__meta"><span class="sa-badge">CS301</span><span>Section A · 3 photos</span></div>'
        "</div>"
        '<span class="sa-pct sa-tone-ok">91%</span></div>'
        '<div class="sa-stats" style="margin:1rem 0 .9rem;">'
        '<div class="sa-stat sa-stat--ok"><div class="sa-stat__value">29</div><div class="sa-stat__label">Present</div></div>'
        '<div class="sa-stat sa-stat--bad"><div class="sa-stat__value">3</div><div class="sa-stat__label">Absent</div></div>'
        '<div class="sa-stat"><div class="sa-stat__value">32</div><div class="sa-stat__label">Enrolled</div></div>'
        "</div>"
        f'<div class="sa-list" style="margin-bottom:0;">{rows}</div>'
        "</div>"
    )


def _portal(kicker: str, title: str, text: str) -> str:
    return (
        f'<p class="sa-kicker sa-kicker--accent">{kicker}</p>'
        f'<h2 style="margin:.35rem 0 .4rem !important;">{title}</h2>'
        f'<p class="sa-lead" style="margin:0 0 1rem;">{text}</p>'
    )


def home_screen(student_page, teacher_page):
    style_bg_home()
    style_base_layout()

    header_home()

    hero_text, hero_visual = st.columns([1.05, 1], gap="large", vertical_alignment="center")
    with hero_text:
        st.html(
            '<div class="sa-hero">'
            '<p class="sa-kicker">Classroom attendance</p>'
            "<h1>Take the register from one photo of the class.</h1>"
            '<p class="sa-lead">Teachers upload a classroom photo or record a roll call. '
            "SmartClass matches each face or voice to the enrolled list and saves the session, "
            "so students can check their own attendance the same day.</p>"
            "</div>"
        )
    with hero_visual:
        st.html(_hero_preview())

    col1, col2 = st.columns(2, gap="medium")
    with col1:
        with st.container(border=True, height="stretch", key="sa_portal_student"):
            image_col, text_col = st.columns([1, 2.4], vertical_alignment="center")
            with image_col:
                img = image_file(_IMG_DIR / "student.png")
                if img:
                    st.image(img, width=130)
            with text_col:
                st.html(
                    _portal(
                        "Students",
                        "Check your attendance",
                        "Sign in with your face or a PIN, join a subject with your teacher's code, "
                        "and see how many classes you need to reach 75%.",
                    )
                )
                if st.button(
                    "Open student portal",
                    type="primary",
                    icon=":material/arrow_forward:",
                    icon_position="right",
                    key="home_open_student",
                ):
                    st.session_state["login_type"] = "student"
                    st.switch_page(student_page)

    with col2:
        with st.container(border=True, height="stretch", key="sa_portal_teacher"):
            image_col, text_col = st.columns([1, 2.4], vertical_alignment="center")
            with image_col:
                img = image_file(_IMG_DIR / "teacher.png")
                if img:
                    st.image(img, width=130)
            with text_col:
                st.html(
                    _portal(
                        "Teachers",
                        "Run your classes",
                        "Create subjects, share join codes, take attendance from photos or voice, "
                        "and export every session as CSV.",
                    )
                )
                if st.button(
                    "Open teacher portal",
                    type="primary",
                    icon=":material/arrow_forward:",
                    icon_position="right",
                    key="home_open_teacher",
                ):
                    st.session_state["login_type"] = "teacher"
                    st.switch_page(teacher_page)

    footer_home()
