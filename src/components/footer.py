import streamlit as st
from pathlib import Path
from src.ui.images import img_to_base64

BASE_DIR = Path(__file__).resolve().parents[2]

# Image loading tolerates missing files (see src/ui/images.py).


def _footer_html() -> str:
    logo_b64 = img_to_base64(BASE_DIR / "static" / "nka.png")
    logo = f'<img src="data:image/png;base64,{logo_b64}" alt="NKA" />' if logo_b64 else ""
    return (
        '<div class="sa-footer">'
        "<p>SmartClass attendance</p>"
        f"<p>Created by{logo}</p>"
        "</div>"
    )


def footer_home():
    st.html(_footer_html())


def footer_dashboard():
    st.html(_footer_html())
