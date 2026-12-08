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


# Text colours below were checked for WCAG AA (4.5:1) against both
# ``bg`` and ``surface`` of their own theme.
_LIGHT = {
    "bg": "#f5f3ee",
    "surface": "#ffffff",
    "raised": "#faf9f6",
    "ink": "#17191c",
    "muted": "#575d66",
    "line": "#e3dfd6",
    "line_strong": "#c9c3b6",
    "accent": "#1f6b4e",
    "accent_hover": "#185a41",
    "accent_ink": "#ffffff",
    "accent_soft": "#e4f0ea",
    "ok": "#1f6b4e",
    "ok_soft": "#e4f0ea",
    "bad": "#b3261e",
    "bad_soft": "#fbeae8",
    "warn": "#8a5300",
    "warn_soft": "#fbf0db",
    "info": "#2a5a8a",
    "info_soft": "#e6eef7",
    "shadow": "rgba(23,25,28,.06)",
}
_DARK = {
    "bg": "#111314",
    "surface": "#191c1e",
    "raised": "#202426",
    "ink": "#ecebe7",
    "muted": "#a3a9b0",
    "line": "#2c3134",
    "line_strong": "#40474b",
    "accent": "#5ec497",
    "accent_hover": "#74d1a8",
    "accent_ink": "#0c1d15",
    "accent_soft": "rgba(94,196,151,.13)",
    "ok": "#6fd0a5",
    "ok_soft": "rgba(111,208,165,.13)",
    "bad": "#f0877c",
    "bad_soft": "rgba(240,135,124,.13)",
    "warn": "#e6b25c",
    "warn_soft": "rgba(230,178,92,.14)",
    "info": "#8ab4e6",
    "info_soft": "rgba(138,180,230,.13)",
    "shadow": "rgba(0,0,0,.35)",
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
