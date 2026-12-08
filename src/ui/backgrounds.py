"""Page backgrounds.

Both pages sit on the flat ``--sa-bg`` ground declared by
``base_layout.style_base_layout``; these stay as separate entry points
because several screens import them. ``base_layout`` re-exports them.
"""

from __future__ import annotations

import streamlit as st

__all__ = ["style_bg_home", "style_bg_dashboard"]

_FLAT = "<style>.stApp { background: var(--sa-bg) !important; }</style>"


def style_bg_home() -> None:
    """Landing page ground."""
    st.html(_FLAT)


def style_bg_dashboard() -> None:
    """Dashboard ground."""
    st.html(_FLAT)
