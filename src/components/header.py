import streamlit as st
from pathlib import Path

from src.ui.images import cached_logo_base64 as img_to_base64

BASE_DIR = Path(__file__).resolve().parents[2]

# Image loading tolerates missing files (see src/ui/images.py): a
# missing logo renders as the wordmark alone, never a startup crash.


def _brand_html() -> str:
    logo_b64 = img_to_base64(BASE_DIR / "static" / "logo.png")
    logo = f'<img src="data:image/png;base64,{logo_b64}" alt="" />' if logo_b64 else ""
    return f'<div class="sa-brand">{logo}<span>SmartClass</span></div>'


def theme_toggle(key_suffix: str = "hdr"):
    if "theme" not in st.session_state:
        st.session_state["theme"] = "light"

    is_dark = st.session_state["theme"] == "dark"
    if st.button(
        "Light mode" if is_dark else "Dark mode",
        key=f"theme_toggle_{key_suffix}",
        type="tertiary",
        icon=":material/light_mode:" if is_dark else ":material/dark_mode:",
        width="stretch" if key_suffix.startswith("sidebar") else "content",
    ):
        st.session_state["theme"] = "light" if is_dark else "dark"
        st.rerun()


def header_home():
    """Top bar of the landing page: wordmark left, theme switch right."""
    with st.container(
        horizontal=True,
        vertical_alignment="center",
        horizontal_alignment="distribute",
        key="sa_topbar_home",
    ):
        st.html(_brand_html())
        theme_toggle("home")


def portal_topbar(key_suffix: str) -> bool:
    """Top bar of the sign-in screens; returns True when Home was clicked."""
    with st.container(
        horizontal=True,
        vertical_alignment="center",
        horizontal_alignment="distribute",
        key=f"sa_topbar_{key_suffix}",
    ):
        st.html(_brand_html())
        with st.container(horizontal=True, horizontal_alignment="right", width="content"):
            clicked = st.button(
                "Home", type="tertiary", key="backbtn", icon=":material/arrow_back:"
            )
            theme_toggle(key_suffix)
    return clicked


def header_dashboard():
    """Wordmark used at the top of the portals."""
    st.html(_brand_html())
