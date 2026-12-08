"""Shared dialog header.

``title`` and ``subtitle`` are HTML-escaped HERE, at the single choke
point — callers pass raw strings and must NOT pre-escape (escaping twice
would render ``&amp;lt;`` literally). This closes the gap where
user-controlled subject/student names flowed into the markup unescaped
(Phase 0 audit 40). The tone comes from a fixed table, never from user
input.
"""

import html

import streamlit as st

# Old preset names map onto the palette's tones (a CSS variable each).
THEMES = {
    "purple": "var(--sa-accent)",
    "teal": "var(--sa-ok)",
    "pink": "var(--sa-bad)",
    "orange": "var(--sa-warn)",
    "blue": "var(--sa-info)",
}


def stats_strip(items) -> None:
    """Row of figures; ``items`` is ``(value, label, tone)`` with tone ``ok``/``bad``/``""``."""
    st.html(
        '<div class="sa-stats" style="margin-top:0;">'
        + "".join(
            f'<div class="sa-stat{" sa-stat--" + tone if tone else ""}">'
            f'<div class="sa-stat__value">{html.escape(str(value))}</div>'
            f'<div class="sa-stat__label">{html.escape(str(label))}</div></div>'
            for value, label, tone in items
        )
        + "</div>"
    )


def note(body_html: str, tone: str = "") -> None:
    """Toned note box. ``body_html`` is trusted markup: escape user text first."""
    cls = f"sa-note sa-note--{tone}" if tone else "sa-note"
    st.html(f'<div class="{cls}">{body_html}</div>')


def dialog_banner(title: str, subtitle: str = "", theme: str = "purple"):
    """Render the dialog header (a toned top rule, title, subtitle)."""
    title = html.escape(str(title))
    subtitle = html.escape(str(subtitle)) if subtitle else ""
    tone = THEMES.get(theme, THEMES["purple"])
    sub_html = f"<p>{subtitle}</p>" if subtitle else ""
    st.markdown(
        f'<div class="sa-dialog-head" style="--sa-tone:{tone};"><h2>{title}</h2>{sub_html}</div>',
        unsafe_allow_html=True,
    )
