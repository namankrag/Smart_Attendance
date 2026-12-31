import streamlit as st

from src.components.header import header_home
from src.components.footer import footer_home
from src.ui.base_layout import style_base_layout, style_bg_home


def _img_3d(name: str, w: int, h: int, cls: str) -> str:
    """A pre-rendered 3D object; the intrinsic size reserves its space while it loads."""
    return f'<img src="/app/static/3d-{name}.webp" width="{w}" height="{h}" alt="" class="{cls}">'


# Sample sessions cycled in the hero: the product's own result screen,
# rendered as HTML (illustrative rows, not real students).
# The CSS cycle in base_layout.py (sa-slot, 14s = 4 slots x 3.5s) assumes exactly 4 sessions.
_SAMPLE_SESSIONS = (
    ("10:05", "Data Structures", "CS301", "Section A · 3 photos", 29, 32, (
        ("Aarav Sharma", "1CS21CS004", True),
        ("Kabir Rao", "1CS21CS022", False),
        ("Meera Iyer", "1CS21CS031", True),
    )),
    ("11:20", "Operating Systems", "CS402", "Section B · 2 photos", 41, 48, (
        ("Diya Menon", "1CS21CS011", True),
        ("Rohan Gupta", "1CS21CS045", True),
        ("Ishaan Verma", "1CS21CS053", False),
    )),
    ("13:40", "Database Systems", "CS355", "Section C · 1 photo", 26, 38, (
        ("Ananya Pillai", "1CS21CS007", False),
        ("Vihaan Joshi", "1CS21CS060", True),
        ("Saanvi Reddy", "1CS21CS038", False),
    )),
    ("15:15", "Computer Networks", "CS371", "Section A · 4 photos", 36, 40, (
        ("Arjun Nair", "1CS21CS002", True),
        ("Nisha Kulkarni", "1CS21CS029", True),
        ("Tanvi Bhat", "1CS21CS057", False),
    )),
)


def _hero_slide(s: int, session) -> str:
    time, title, code, meta, present_n, enrolled, rows = session
    pct = round(present_n * 100 / enrolled)
    tone = "ok" if pct >= 75 else "warn"
    rows_html = "".join(
        f'<div class="sa-row" style="--i:{i};"><span class="sa-dot {"sa-fill-ok" if present else "sa-fill-bad"}"></span>'
        f'<div class="sa-row__main">{name}<div class="sa-row__sub">{usn}</div></div>'
        f'<span class="sa-flip {"sa-tone-ok" if present else "sa-tone-bad"}" style="font-size:.85rem;font-weight:600;">'
        f'{"Present" if present else "Absent"}</span></div>'
        for i, (name, usn, present) in enumerate(rows)
    )
    return (
        f'<div class="sa-slide" style="--s:{s};">'
        '<div class="sa-card__head"><div>'
        f'<p class="sa-kicker">Session saved · {time}</p>'
        f'<p class="sa-card__title" style="margin-top:.3rem;">{title}</p>'
        f'<div class="sa-card__meta"><span class="sa-badge">{code}</span><span>{meta}</span></div>'
        "</div>"
        f'<span class="sa-pct sa-tone-{tone}">{pct}%</span></div>'
        f'<div class="sa-meter"><span class="sa-fill-{tone}" style="width:{pct}%;"></span></div>'
        '<div class="sa-stats" style="margin:1rem 0 .9rem;">'
        f'<div class="sa-stat sa-stat--ok"><div class="sa-stat__value">{present_n}</div><div class="sa-stat__label">Present</div></div>'
        f'<div class="sa-stat sa-stat--bad"><div class="sa-stat__value">{enrolled - present_n}</div><div class="sa-stat__label">Absent</div></div>'
        f'<div class="sa-stat"><div class="sa-stat__value">{enrolled}</div><div class="sa-stat__label">Enrolled</div></div>'
        "</div>"
        f'<div class="sa-list" style="margin-bottom:0;">{rows_html}</div>'
        "</div>"
    )


def _hero_preview() -> str:
    slides = "".join(_hero_slide(s, session) for s, session in enumerate(_SAMPLE_SESSIONS))
    return (
        '<div class="sa-stage" aria-hidden="true">'
        f'{_img_3d("camera", 440, 391, "sa-3d sa-3d--camera")}'
        f'<div class="sa-card sa-preview"><div class="sa-slides">{slides}</div></div></div>'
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
            '<h1>Take the register from <span class="sa-grad">one photo</span> of the class.</h1>'
            '<p class="sa-lead">Teachers upload a classroom photo. '
            "SmartClass matches each face to the enrolled list and saves the session, "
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
                st.html(_img_3d("student", 440, 380, "sa-portal-img"))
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
                st.html(_img_3d("teacher", 393, 440, "sa-portal-img"))
            with text_col:
                st.html(
                    _portal(
                        "Teachers",
                        "Run your classes",
                        "Create subjects, share join codes, take attendance from photos, "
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
