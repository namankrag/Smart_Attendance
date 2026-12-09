"""Shared UI theme: fonts and palette.

One palette per theme, emitted once as CSS custom properties (``--sa-*``)
by ``base_layout.style_base_layout``. Components use ``var(--sa-…)`` in
their markup instead of picking their own colours, so a theme switch
recolours everything at once and text always sits on a background it was
checked against.

Fonts
-----
Fonts are loaded with a ``<link>`` tag (``load_fonts``), never with a
CSS ``@import``: ``@import`` inside an injected ``<style>`` block is
render-blocking and, per audit 48, the old ``@import`` never actually
loaded the fonts it named.
"""

from __future__ import annotations

import streamlit as st

__all__ = [
    "FONT_LINK_URL",
    "FONT_LINK_TAG",
    "load_fonts",
    "theme_palette",
    "is_dark_theme",
    "css_variables",
]

# IBM Plex Sans (UI), IBM Plex Mono (codes, figures, labels), Source Serif 4 (headings).
FONT_LINK_URL = (
    "https://fonts.googleapis.com/css2?"
    "family=IBM+Plex+Sans:wght@400;500;600;700"
    "&family=IBM+Plex+Mono:wght@500;600"
    "&family=Source+Serif+4:opsz,wght@8..60,600;8..60,700"
    "&display=swap"
)
FONT_LINK_TAG = (
    f'<link rel="preconnect" href="https://fonts.googleapis.com">'
    f'<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
    f'<link rel="stylesheet" href="{FONT_LINK_URL}">'
)


def load_fonts() -> None:
    """Emit the font ``<link>`` tags (the browser caches the stylesheet)."""
    st.html(FONT_LINK_TAG)


def is_dark_theme() -> bool:
    """True when the user picked the dark theme (session key ``theme``)."""
    return st.session_state.get("theme", "light") == "dark"


# "Chalkboard" palette: green-black ground, chalk-yellow accent (matches
# the yellow logo). Status colours stay green / red / orange so the brand
# accent is never read as a status. Text colours below were checked for
# WCAG AA (4.5:1) against both ``bg`` and ``surface`` of their own theme
# (tests/test_theme_contrast.py).
_LIGHT = {
    "bg": "#f4f1e8",
    "surface": "#fffdf8",
    "raised": "#f8f4e9",
    "ink": "#1a1d1b",
    "muted": "#565c58",
    "line": "#e4dfd1",
    "line_strong": "#c4bca7",
    "accent": "#7d5400",
    "accent_hover": "#664400",
    "accent_ink": "#ffffff",
    "accent_soft": "#f6ead0",
    "ok": "#1f6b4e",
    "ok_soft": "#e3f0e9",
    "bad": "#b3261e",
    "bad_ink": "#ffffff",
    "bad_soft": "#fbeae8",
    "warn": "#a3420c",
    "warn_soft": "#fbe9dd",
    "info": "#2a5a8a",
    "info_soft": "#e6eef7",
    "shadow": "rgba(26,29,27,.08)",
    "grid": "rgba(26,29,27,.055)",
}
_DARK = {
    "bg": "#0f1412",
    "surface": "#151c19",
    "raised": "#1c2521",
    "ink": "#eceae2",
    "muted": "#a4ada7",
    "line": "#26302b",
    "line_strong": "#3b4741",
    "accent": "#f2c14e",
    "accent_hover": "#f7d06f",
    "accent_ink": "#1b1503",
    "accent_soft": "rgba(242,193,78,.13)",
    "ok": "#6fd0a5",
    "ok_soft": "rgba(111,208,165,.13)",
    "bad": "#f0877c",
    "bad_ink": "#1f0d0b",
    "bad_soft": "rgba(240,135,124,.13)",
    "warn": "#f59e5b",
    "warn_soft": "rgba(245,158,91,.14)",
    "info": "#8ab4e6",
    "info_soft": "rgba(138,180,230,.13)",
    "shadow": "rgba(0,0,0,.45)",
    "grid": "rgba(236,234,226,.04)",
}


def theme_palette(dark: bool) -> dict:
    """Colour palette for ``dark`` / light mode (a copy; safe to mutate)."""
    return dict(_DARK if dark else _LIGHT)


def css_variables(dark: bool) -> str:
    """``:root`` block declaring every palette entry as ``--sa-<name>``."""
    decls = "".join(
        f"--sa-{name.replace('_', '-')}:{value};" for name, value in theme_palette(dark).items()
    )
    return f":root{{{decls}color-scheme:{'dark' if dark else 'light'};}}"
