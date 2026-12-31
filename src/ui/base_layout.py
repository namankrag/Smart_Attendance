"""Shared visual language for the SmartClass Streamlit app.

The palette lives in ``src/ui/theme.py``, fonts in ``.streamlit/config.toml``; page backgrounds in
``src/ui/backgrounds.py`` (re-exported here so existing imports keep
working). This module declares the palette as ``--sa-*`` CSS variables,
restyles Streamlit's widgets with them, and defines the small set of
``sa-*`` classes components use in their own markup.
"""

import streamlit as st

from src.ui.backgrounds import style_bg_dashboard, style_bg_home
from src.ui.theme import css_variables, is_dark_theme as _is_dark_theme

__all__ = [
    "is_dark_theme",
    "style_bg_home",
    "style_bg_dashboard",
    "style_base_layout",
]


def is_dark_theme() -> bool:
    return _is_dark_theme()


# Button colour by meaning, matched on the Streamlit key class (st-key-<key>).
# Each tone: (key selectors, resting declarations, hover declarations).
_TONES = (
    # The final "yes, remove it" in a confirmation dialog: solid red.
    (
        ('[class*="delete_confirm"]', '[class*="st-key-unenroll_confirm"]'),
        "--edge:color-mix(in srgb, var(--sa-bad) 60%, black); --lift:3px; background:var(--sa-bad); border:1px solid var(--sa-bad); color:var(--sa-bad-ink)",
        "background:var(--sa-bad); border-color:var(--sa-bad); filter:brightness(1.08)",
    ),
    # Opening a delete, removing, rejecting, marking absent: red outline.
    (
        (
            '[class*="st-key-delete"]:not([class*="cancel"]):not([class*="confirm"])',
            '[class*="st-key-unenroll_"]:not([class*="cancel"]):not([class*="confirm"])',
            '[class*="st-key-privacy_"]',
            '[class*="st-key-reject_"]',
            '[class*="st-key-dlg_del_"]',
            '[class*="st-key-btn_remove_ws_img"]',
            '[class*="st-key-btn_clear_photos"]',
            '[class*="st-key-dlg_clear_all"]',
            '[class*="st-key-abs_"]',
            '[class*="st-key-mark_absent_"]',
            '[class*="st-key-absent_history_"]',
        ),
        "--edge:var(--sa-bad); background:var(--sa-surface); border:1px solid var(--sa-bad); color:var(--sa-bad)",
        "background:var(--sa-bad-soft); border-color:var(--sa-bad)",
    ),
    # Presence and approval: green outline.
    (
        (
            '[class*="st-key-pres_"]',
            '[class*="st-key-approve_"]',
            '[class*="st-key-mark_present_"]',
            '[class*="st-key-attended_history_"]',
        ),
        "--edge:var(--sa-ok); background:var(--sa-surface); border:1px solid var(--sa-ok); color:var(--sa-ok)",
        "background:var(--sa-ok-soft); border-color:var(--sa-ok)",
    ),
)
_SCOPE = ':is(.stApp, [data-testid="stDialog"])'


def _tone_css() -> str:
    """Tone rules. They match the generic button[kind] rules' specificity and
    come after them, so a tone always wins over the neutral look."""

    def important(decls: str) -> str:
        return "; ".join(f"{d.strip()} !important" for d in decls.split(";") if d.strip())

    rules = []
    for selectors, rest, hover in _TONES:
        rules.append(", ".join(f"{_SCOPE} {s} button" for s in selectors) + f" {{ {important(rest)}; }}")
        rules.append(", ".join(f"{_SCOPE} {s} button *" for s in selectors) + " { color:inherit !important; }")
        rules.append(
            ", ".join(f"{_SCOPE} {s} button:hover" for s in selectors)
            + f" {{ {important(hover)}; }}"
        )
    return "\n".join(rules)


_CSS = """
#MainMenu, footer { visibility:hidden !important; }
[data-testid="stAppDeployButton"], [data-testid="stDecoration"] { display:none !important; }
[data-testid="stHeader"] { background:transparent !important; }

/* ── Ground and type ─────────────────────────────────────────── */
/* A faint ruled grid, like a register page, fading out below the page head. */
.stApp{color:var(--sa-ink);background:
  radial-gradient(120% 70% at 50% 0%, transparent 0%, var(--sa-bg) 75%),
  linear-gradient(var(--sa-grid) 1px, transparent 1px) 0 0/28px 28px,
  linear-gradient(90deg, var(--sa-grid) 1px, transparent 1px) 0 0/28px 28px,
  var(--sa-bg) !important;}
html, body, .stApp, .stApp input, .stApp textarea, .stApp button {
  font-family:'IBM Plex Sans', system-ui, sans-serif;
}
.block-container { max-width:1120px; padding-top:1.4rem !important; padding-bottom:3rem !important; }
:where(.stApp, [data-testid="stDialog"]) :where(p, li, label), :where([data-testid="stMarkdownContainer"]) { color:var(--sa-ink); }
[data-testid="stText"], [data-testid="stText"] * { color:var(--sa-ink); }
.stApp h1, .stApp h2, .stApp h3, .stApp h4 {
  font-family:'Source Serif 4', Georgia, serif !important; color:var(--sa-ink) !important;
  font-weight:600 !important; letter-spacing:-.015em;
}
.stApp h1 { font-size:clamp(1.9rem,3.6vw,2.7rem) !important; line-height:1.12 !important; }
.stApp h2 { font-size:clamp(1.45rem,2.6vw,1.9rem) !important; line-height:1.2 !important; }
.stApp h3 { font-size:1.2rem !important; }
.stApp a { color:var(--sa-accent); text-underline-offset:3px; }
.stApp code { font-family:'IBM Plex Mono', monospace; background:var(--sa-raised); color:var(--sa-ink); }
hr, [data-testid="stDivider"] hr { border:0 !important; height:1px; background:var(--sa-line) !important; margin:1.4rem 0; }
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] * {
  color:var(--sa-muted) !important; opacity:1 !important;
}
:focus-visible { outline:2px solid var(--sa-accent) !important; outline-offset:2px; }

/* ── Buttons: one raised key shape; each kind only sets its fill, ink and edge colour ── */
/* Descendant, not child: a button with help= sits inside a tooltip wrapper. */
:is([data-testid="stButton"], [data-testid="stDownloadButton"], [data-testid="stFormSubmitButton"]) button {
  --edge:var(--sa-line-strong); --lift:2px;
  min-height:2.75rem; border-radius:10px; padding:.5rem 1rem;
  font-weight:600; font-size:.94rem; letter-spacing:0; box-shadow:0 var(--lift) 0 var(--edge) !important;
  transition:background-color .18s ease, border-color .18s ease, color .18s ease,
    transform .18s cubic-bezier(.2,.7,.2,1), box-shadow .18s cubic-bezier(.2,.7,.2,1);
}
:is([data-testid="stButton"], [data-testid="stDownloadButton"], [data-testid="stFormSubmitButton"]) button p { font-weight:600; font-size:.94rem; }
:is([data-testid="stButton"], [data-testid="stDownloadButton"], [data-testid="stFormSubmitButton"]) button:hover:not(:disabled) {
  transform:translateY(-1px); box-shadow:0 calc(var(--lift) + 1px) 0 var(--edge), 0 12px 20px -10px var(--edge) !important;
}
:is([data-testid="stButton"], [data-testid="stDownloadButton"], [data-testid="stFormSubmitButton"]) button:active:not(:disabled) {
  transform:translateY(var(--lift)); box-shadow:0 0 0 var(--edge) !important; transition-duration:.05s;
}
.stApp button[kind="primary"], .stApp button[kind="primaryFormSubmit"] {
  --edge:var(--sa-btn-edge); --lift:3px;
  background:var(--sa-btn) !important; border:1px solid var(--sa-btn-edge) !important;
}
.stApp button[kind="primary"], .stApp button[kind="primary"] *,
.stApp button[kind="primaryFormSubmit"], .stApp button[kind="primaryFormSubmit"] * { color:var(--sa-btn-ink) !important; }
.stApp button[kind="primary"]:hover, .stApp button[kind="primaryFormSubmit"]:hover { background:var(--sa-btn-hover) !important; }
.stApp button[kind="secondary"], .stApp button[kind="secondaryFormSubmit"] {
  background:var(--sa-surface) !important; border:1px solid var(--sa-line-strong) !important;
}
.stApp button[kind="secondary"], .stApp button[kind="secondary"] *,
.stApp button[kind="secondaryFormSubmit"], .stApp button[kind="secondaryFormSubmit"] * { color:var(--sa-ink) !important; }
.stApp button[kind="secondary"]:hover, .stApp button[kind="secondaryFormSubmit"]:hover {
  --edge:var(--sa-btn-edge); border-color:var(--sa-btn-edge) !important; background:var(--sa-accent-soft) !important; }
.stApp button[kind="tertiary"] { --edge:transparent; background:transparent !important; border:1px solid transparent !important; }
.stApp button[kind="tertiary"], .stApp button[kind="tertiary"] * { color:var(--sa-accent) !important; }
.stApp button[kind="tertiary"]:hover { background:var(--sa-accent-soft) !important; }
__TONES__
.stApp button:disabled, .stApp button[disabled] { --edge:transparent !important; opacity:.45 !important; cursor:not-allowed !important; transform:none !important; }

/* ── Fields ───────────────────────────────────────────────────── */
[data-testid="stTextInputRootElement"], [data-testid="stNumberInputContainer"],
[data-testid="stTextArea"] textarea, [data-baseweb="select"] > div, [data-testid="stDateInput"] [data-baseweb="input"] {
  background:var(--sa-surface) !important; border:1px solid var(--sa-line-strong) !important;
  border-radius:8px !important; box-shadow:none !important;
}
[data-testid="stTextInputRootElement"] > div, [data-baseweb="base-input"], [data-baseweb="input"] > div {
  background:transparent !important;
}
.stApp input, .stApp textarea { color:var(--sa-ink) !important; -webkit-text-fill-color:var(--sa-ink) !important; caret-color:var(--sa-accent); }
.stApp input::placeholder, .stApp textarea::placeholder { color:var(--sa-muted) !important; -webkit-text-fill-color:var(--sa-muted) !important; opacity:1; }
/* "Press Enter to apply" hint and the character counter. */
[data-testid="InputInstructions"], [data-testid="InputInstructions"] * { color:var(--sa-muted) !important; opacity:1 !important; }
/* Chrome autofill paints its own light fill; an inset shadow is the only way to cover it. */
.stApp input:-webkit-autofill, .stApp input:-webkit-autofill:hover, .stApp input:-webkit-autofill:focus {
  -webkit-box-shadow:0 0 0 1000px var(--sa-surface) inset !important; box-shadow:0 0 0 1000px var(--sa-surface) inset !important;
  -webkit-text-fill-color:var(--sa-ink) !important; caret-color:var(--sa-ink); transition:background-color 9999s ease-out 0s;
}
/* The outer field draws the focus ring; the inner input must not draw a second one. */
[data-testid="stTextInputRootElement"] [data-baseweb="base-input"] { border:0 !important; box-shadow:none !important; }
[data-testid="stTextInputRootElement"]:focus-within, [data-baseweb="select"]:focus-within > div,
[data-testid="stTextArea"] textarea:focus {
  border-color:var(--sa-accent) !important; box-shadow:0 0 0 3px var(--sa-accent-soft) !important;
}
[data-testid="stWidgetLabel"], [data-testid="stWidgetLabel"] * { color:var(--sa-ink) !important; font-weight:600 !important; font-size:.9rem !important; }
[data-testid="stTextInputRootElement"] button { background:transparent !important; border:0 !important; }
[data-testid="stTextInputRootElement"] button *, [data-baseweb="select"] svg { color:var(--sa-muted) !important; fill:var(--sa-muted) !important; }
[data-baseweb="select"] span, [data-baseweb="select"] div { color:var(--sa-ink); }
[data-baseweb="popover"] ul, [data-baseweb="popover"] [role="listbox"], [data-baseweb="menu"] {
  background:var(--sa-surface) !important; border:1px solid var(--sa-line) !important; border-radius:8px !important;
}
[data-baseweb="popover"] li, [data-baseweb="popover"] li * { color:var(--sa-ink) !important; background:transparent; }
[data-baseweb="popover"] li:hover, [data-baseweb="popover"] li[aria-selected="true"] { background:var(--sa-accent-soft) !important; }
/* Streamlit 1.6x+ builds selectboxes with React Aria: match by role, not class. */
[data-testid="stSelectbox"] [role="group"], [data-testid="stMultiSelect"] [role="group"] {
  background:var(--sa-surface) !important; border:1px solid var(--sa-line-strong) !important;
  border-radius:8px !important; box-shadow:none !important;
}
[data-testid="stSelectbox"] [role="group"]:focus-within { border-color:var(--sa-accent) !important; box-shadow:0 0 0 3px var(--sa-accent-soft) !important; }
[data-testid="stSelectbox"] [role="group"] *, [data-testid="stSelectbox"] svg { color:var(--sa-ink) !important; }
[data-testid="stSelectbox"] [role="group"] button { background:transparent !important; border:0 !important; box-shadow:none !important; }
div:has(> [role="listbox"]) { background:var(--sa-surface) !important; border:1px solid var(--sa-line) !important; border-radius:8px !important; }
[role="listbox"] [role="option"], [role="listbox"] [role="option"] * { color:var(--sa-ink) !important; }
[role="listbox"] [role="option"][data-focused], [role="listbox"] [role="option"][data-hovered],
[role="listbox"] [role="option"][aria-selected="true"] { background:var(--sa-accent-soft) !important; }
[data-baseweb="calendar"], [data-baseweb="calendar"] div { background:var(--sa-surface) !important; color:var(--sa-ink) !important; }
[data-testid="stCheckbox"] label span, [data-testid="stCheckbox"] p { color:var(--sa-ink) !important; }

/* ── Tabs, expanders, containers ──────────────────────────────── */
/* Match tabs by ARIA role: Streamlit 1.6x+ dropped the data-baseweb="tab" markup. */
[role="tablist"] { gap:.25rem; border-bottom:1px solid var(--sa-line); }
[role="tab"] { background:transparent !important; padding:.6rem .9rem !important; }
[role="tab"] p { color:var(--sa-muted) !important; font-weight:600 !important; font-size:.95rem !important; transition:color .15s ease; }
[role="tab"]:hover p { color:var(--sa-ink) !important; }
[role="tab"][aria-selected="true"] p { color:var(--sa-ink) !important; }
[data-baseweb="tab-highlight"] { background:var(--sa-accent) !important; height:2px !important; }
[data-baseweb="tab-border"] { display:none; }
[data-testid="stExpander"] details { background:var(--sa-surface); border:1px solid var(--sa-line) !important; border-radius:10px !important; }
[data-testid="stExpander"] summary, [data-testid="stExpander"] summary * { color:var(--sa-ink) !important; fill:var(--sa-ink) !important; }
[data-testid="stExpander"] summary { background:transparent !important; }
[data-testid="stExpander"] summary:hover, [data-testid="stExpander"] summary:focus-visible { background:var(--sa-raised) !important; }
/* Bordered and keyed st.containers carry the scroll attribute; layout-only keyed ones are excluded. */
[data-testid="stVerticalBlock"][data-test-scroll-behavior]:not([class*="st-key-sa_narrow"]):not([class*="st-key-sa_topbar"]) {
  background:var(--sa-surface); border-color:var(--sa-line) !important; border-radius:12px !important;
}

/* A fragment gets the same wrapper; around a list of cards it must not paint a panel behind them. */
[data-testid="stVerticalBlock"][data-test-scroll-behavior]:has(> [data-testid="stLayoutWrapper"] > [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"] .sa-card--bare) {
  background:transparent !important; }

/* ── Media inputs ─────────────────────────────────────────────── */
[data-testid="stFileUploader"] section, [data-testid="stFileUploaderDropzone"], [data-testid="stCameraInput"],
[data-testid="stAudioInput"] {
  background:var(--sa-surface) !important; border:1px dashed var(--sa-line-strong) !important; border-radius:10px !important;
}
[data-testid="stFileUploader"] *, [data-testid="stCameraInput"] *, [data-testid="stAudioInput"] * { color:var(--sa-ink); }
[data-testid="stFileUploader"] small, [data-testid="stFileUploaderDropzoneInstructions"] span { color:var(--sa-muted) !important; }
[data-testid="stFileUploader"] button, [data-testid="stCameraInput"] button {
  background:var(--sa-surface) !important; border:1px solid var(--sa-line-strong) !important;
  border-radius:8px !important; box-shadow:none !important;
}
[data-testid="stFileUploader"] button, [data-testid="stFileUploader"] button *,
[data-testid="stCameraInput"] button, [data-testid="stCameraInput"] button * { color:var(--sa-ink) !important; fill:var(--sa-ink) !important; }
/* The "?" beside a label is an outline icon in a button: undo the button look and the solid fill. */
[data-testid="stWidgetLabel"] [data-testid="stTooltipIcon"] button { background:transparent !important; border:0 !important; }
[data-testid="stWidgetLabel"] [data-testid="stTooltipIcon"] svg, [data-testid="stWidgetLabel"] [data-testid="stTooltipIcon"] svg * {
  stroke:var(--sa-muted) !important; fill:none !important; }
/* config.toml pins base="light", so these widgets paint light-grey insides in both themes. */
[data-testid="stAudioInput"] div, [data-testid="stAudioInput"] span,
[data-testid="stCameraInput"] div { background-color:transparent !important; }
[data-testid="stAudioInputWaveformTimeCode"] { color:var(--sa-muted) !important; }
[data-testid="stFileChip"] { background:var(--sa-raised) !important; border:1px solid var(--sa-line-strong) !important; color:var(--sa-ink) !important; }
/* Idle-waveform dots ship in near-black, invisible on the dark box. */
[data-testid="stAudioInput"] div:has(+ [data-testid="stAudioInputWaveSurfer"]) > div {
    background-image:radial-gradient(color-mix(in srgb, var(--sa-muted) 45%, transparent) 40%, transparent 40%) !important;
}
[data-testid="stImage"] img, [data-testid="stCameraInput"] img, [data-testid="stCameraInput"] video { border-radius:8px; }

/* ── Feedback ─────────────────────────────────────────────────── */
[data-testid="stAlertContainer"] { border-radius:10px !important; border:1px solid var(--sa-line); background:var(--sa-surface) !important; }
[data-testid="stAlertContainer"] * { color:var(--sa-ink) !important; }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]) { background:var(--sa-ok-soft) !important; border-color:var(--sa-ok); }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"]) { background:var(--sa-info-soft) !important; border-color:var(--sa-info); }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]) { background:var(--sa-warn-soft) !important; border-color:var(--sa-warn); }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]) { background:var(--sa-bad-soft) !important; border-color:var(--sa-bad); }
[data-testid="stAlertContentSuccess"] svg { color:var(--sa-ok) !important; fill:var(--sa-ok) !important; }
[data-testid="stAlertContentInfo"] svg { color:var(--sa-info) !important; fill:var(--sa-info) !important; }
[data-testid="stAlertContentWarning"] svg { color:var(--sa-warn) !important; fill:var(--sa-warn) !important; }
[data-testid="stAlertContentError"] svg { color:var(--sa-bad) !important; fill:var(--sa-bad) !important; }
[data-testid="stToast"] { background:var(--sa-surface) !important; border:1px solid var(--sa-line); border-radius:10px; }
[data-testid="stToast"] * { color:var(--sa-ink) !important; }
[data-testid="stSpinner"] * { color:var(--sa-muted) !important; }
[data-testid="stTooltipContent"], [data-baseweb="tooltip"] div { background:var(--sa-ink) !important; color:var(--sa-bg) !important; }
[data-testid="stDataFrame"], [data-testid="stTable"] { border:1px solid var(--sa-line); border-radius:10px; overflow:hidden; }
[data-testid="stTable"] table, [data-testid="stTable"] th, [data-testid="stTable"] td { color:var(--sa-ink) !important; border-color:var(--sa-line) !important; background:var(--sa-surface); }

/* ── Dialogs ──────────────────────────────────────────────────── */
[data-testid="stDialog"] [role="dialog"] {
  background:var(--sa-surface) !important; border:1px solid var(--sa-line) !important;
  border-radius:14px !important; box-shadow:0 24px 64px var(--sa-shadow) !important;
}
[data-testid="stDialog"] [role="dialog"] > div { background:transparent !important; }
[data-testid="stDialog"] { background:rgba(10,12,14,.55) !important; }
[data-testid="stDialog"] div:has(> [role="dialog"]) { background:transparent !important; box-shadow:none !important; }
/* The built-in title duplicates the sa-dialog-head heading: hide it visually, keep it for screen readers. */
[data-testid="stDialog"] [role="dialog"] h2:not([data-testid="stMarkdownContainer"] h2) {
  position:absolute !important; width:1px !important; height:1px !important; overflow:hidden !important;
  clip:rect(0 0 0 0) !important; white-space:nowrap !important; margin:0 !important; padding:0 !important;
}
[data-testid="stDialog"] h2 { font-size:1.3rem !important; }
/* Hiding the title collapses the header, so the dialog banner overlaps the close button: lift it above.
   Keep Streamlit's absolute position: position:relative stretched the button across the dialog. */
[data-testid="stDialog"] button[aria-label*="close" i] {
  background:transparent !important; border:0 !important; box-shadow:none !important; z-index:5;
}
[data-testid="stDialog"] button[aria-label*="close" i] * { color:var(--sa-ink) !important; fill:var(--sa-ink) !important; }
[data-testid="stDialog"] [data-testid="stCodeBlock"], [data-testid="stDialog"] pre {
  background:var(--sa-raised) !important; border:1px solid var(--sa-line) !important; border-radius:8px !important;
}
[data-testid="stDialog"] pre * { color:var(--sa-ink) !important; }

/* ── Sidebar ──────────────────────────────────────────────────── */
[data-testid="stSidebar"] { background:var(--sa-surface) !important; border-right:1px solid var(--sa-line) !important; }
[data-testid="stSidebar"] *:not(button):not(button *):not(svg):not(svg *) { color:var(--sa-ink); }
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] * {
  font-family:'IBM Plex Mono', monospace !important; font-size:.72rem !important; letter-spacing:.08em; color:var(--sa-muted) !important;
}
[data-testid="stSidebar"] [data-testid="stButton"] > button { justify-content:flex-start; margin-bottom:.15rem; }
[data-testid="stSidebar"] [data-testid="stButton"] > button > div { justify-content:flex-start; width:100%; }
/* :hover listed too, or the generic primary hover rule wins and paints green text on green. */
[data-testid="stSidebar"] button[kind="primary"], [data-testid="stSidebar"] button[kind="primary"]:hover {
  --edge:transparent; background:var(--sa-accent-soft) !important; border-color:transparent !important; /* the active nav item is a state, not a call to action */
}
[data-testid="stSidebar"] button[kind="primary"], [data-testid="stSidebar"] button[kind="primary"] * { color:var(--sa-accent) !important; }
[data-testid="stSidebar"] button[kind="tertiary"], [data-testid="stSidebar"] button[kind="tertiary"] * { color:var(--sa-ink) !important; }
[data-testid="stSidebar"] button[kind="tertiary"]:hover { background:var(--sa-raised) !important; }
[data-testid="stSidebarCollapsedControl"] button, [data-testid="stExpandSidebarButton"],
[data-testid="stSidebarCollapseButton"] button {
  background:var(--sa-surface) !important; border-radius:8px !important;
  border:1px solid color-mix(in srgb, var(--sa-accent) 45%, var(--sa-line-strong)) !important;
}
[data-testid="stSidebarCollapsedControl"] button:hover, [data-testid="stExpandSidebarButton"]:hover,
[data-testid="stSidebarCollapseButton"] button:hover { background:var(--sa-accent-soft) !important; border-color:var(--sa-accent) !important; }
/* The arrow is a Material-font span, not an svg. No angle brackets in this CSS: the st.html sanitiser drops the whole style block. */
[data-testid="stSidebarCollapsedControl"] :is(svg, span), [data-testid="stExpandSidebarButton"] :is(svg, span),
[data-testid="stSidebarCollapseButton"] :is(svg, span) { color:var(--sa-accent) !important; fill:var(--sa-accent) !important; }

/* ── Home portal cards: fill the equal-height card, pin the button to the bottom ── */
:is(.st-key-sa_portal_student, .st-key-sa_portal_teacher) > [data-testid="stLayoutWrapper"] { flex:1; }
:is(.st-key-sa_portal_student, .st-key-sa_portal_teacher) [data-testid="stHorizontalBlock"] { height:100%; }
:is(.st-key-sa_portal_student, .st-key-sa_portal_teacher) [data-testid="stColumn"] { display:flex; flex-direction:column; }
:is(.st-key-sa_portal_student, .st-key-sa_portal_teacher) [data-testid="stColumn"] > [data-testid="stVerticalBlock"] { flex:1; }
:is(.st-key-sa_portal_student, .st-key-sa_portal_teacher) [data-testid="stElementContainer"]:has([data-testid="stButton"]) { margin-top:auto; }

/* ── sa-* building blocks used by components ──────────────────── */
.sa-kicker { font-family:'IBM Plex Mono', monospace; font-size:.74rem; font-weight:600; letter-spacing:.09em;
  text-transform:uppercase; color:var(--sa-muted); margin:0; }
.sa-kicker--accent { color:var(--sa-accent); }
/* Chalk dash before page kickers: the one recurring brand mark. */
.sa-page-head .sa-kicker--accent::before, .sa-hero .sa-kicker::before {
  content:""; display:inline-block; width:1.4rem; height:2px; margin-right:.55rem;
  background:var(--sa-accent); vertical-align:middle; border-radius:2px; }
/* A label for a group of widgets, styled like Streamlit's own widget labels. */
.sa-label { font-weight:600; font-size:.9rem; color:var(--sa-ink); margin:0 0 .35rem; }
.sa-label span { font-weight:400; color:var(--sa-muted); }
.sa-lead { color:var(--sa-muted) !important; font-size:1.02rem; line-height:1.6; margin:.35rem 0 0; max-width:62ch; }
.sa-badge { display:inline-block; font-family:'IBM Plex Mono', monospace; font-size:.8rem; font-weight:600;
  padding:.15rem .5rem; border-radius:6px; background:var(--sa-raised); color:var(--sa-ink);
  border:1px solid var(--sa-line); }
.sa-page-head { margin:.4rem 0 1.4rem; }
.sa-page-head h1, .sa-page-head h2 { margin:.3rem 0 0 !important; padding:0 !important; }

.sa-note { border:1px solid var(--sa-line); background:var(--sa-raised); color:var(--sa-ink);
  border-radius:10px; padding:.85rem 1rem; margin:0 0 1rem; line-height:1.55; }
.sa-note b, .sa-note strong { color:inherit; }
.sa-note--ok { background:var(--sa-ok-soft); border-color:var(--sa-ok); }
.sa-note--bad { background:var(--sa-bad-soft); border-color:var(--sa-bad); }
.sa-note--warn { background:var(--sa-warn-soft); border-color:var(--sa-warn); }
.sa-note--info { background:var(--sa-info-soft); border-color:var(--sa-info); }
.sa-note p { margin:0; color:var(--sa-ink) !important; }
.sa-note .sa-note__title { font-weight:700; margin-bottom:.2rem; }

.sa-empty { text-align:center; padding:2.2rem 1.2rem; border:1px dashed var(--sa-line-strong);
  border-radius:12px; background:var(--sa-surface); margin:.6rem 0 1rem; }
.sa-empty__title { font-family:'Source Serif 4', Georgia, serif; font-size:1.15rem; font-weight:600; color:var(--sa-ink); margin:0 0 .3rem; }
.sa-empty__text { color:var(--sa-muted) !important; font-size:.94rem; margin:0 auto; max-width:46ch; }

.sa-stats { display:flex; flex-wrap:wrap; gap:0;
  background:var(--sa-surface); border:1px solid var(--sa-line); border-radius:12px; overflow:hidden; margin:1rem 0 1.4rem; }
.sa-stat { flex:1 1 118px; background:var(--sa-surface); padding:1rem 1.1rem; box-shadow:1px 0 0 var(--sa-line), 0 1px 0 var(--sa-line); }
.sa-stat__value { font-family:'IBM Plex Mono', monospace; font-size:1.65rem; font-weight:600; color:var(--sa-ink); line-height:1.1; }
.sa-stat__label { font-size:.8rem; color:var(--sa-muted); margin-top:.3rem; }
.sa-stat--ok .sa-stat__value { color:var(--sa-ok); }
.sa-stat--bad .sa-stat__value { color:var(--sa-bad); }

.sa-card { background:var(--sa-surface); border:1px solid var(--sa-line); border-radius:12px;
  padding:1.15rem 1.25rem; margin:0 0 .75rem; transition:border-color .15s ease; }
[data-testid="stVerticalBlock"][data-test-scroll-behavior] { transition:border-color .15s ease; }
[data-testid="stVerticalBlock"][data-test-scroll-behavior]:has(.sa-card--bare):hover { border-color:var(--sa-line-strong) !important; }
.sa-card:hover { border-color:var(--sa-line-strong); }
/* Card markup inside a bordered st.container: the container draws the frame. */
.sa-card--bare, .sa-card--bare:hover { background:transparent; border:0; padding:0; margin:0; }
.sa-card__head { display:flex; justify-content:space-between; align-items:flex-start; gap:.75rem; flex-wrap:wrap; }
.sa-card__title { font-family:'Source Serif 4', Georgia, serif; font-size:1.2rem; font-weight:600; color:var(--sa-ink); margin:0 0 .35rem; line-height:1.25; }
.sa-card__meta { display:flex; gap:.5rem; align-items:center; flex-wrap:wrap; color:var(--sa-muted); font-size:.88rem; }
.sa-facts { display:flex; flex-wrap:wrap; gap:.4rem 1.4rem; margin:.9rem 0 0; padding:.8rem 0 0; border-top:1px solid var(--sa-line); }
.sa-fact { font-size:.88rem; color:var(--sa-muted); }
.sa-fact b { font-family:'IBM Plex Mono', monospace; font-weight:600; color:var(--sa-ink); margin-right:.3rem; }
.sa-pct { font-family:'IBM Plex Mono', monospace; font-size:1.35rem; font-weight:600; }
.sa-meter { height:6px; border-radius:99px; background:var(--sa-raised); border:1px solid var(--sa-line); overflow:hidden; margin-top:.85rem; }
.sa-meter > span { display:block; height:100%; border-radius:99px; }
.sa-tone-ok { color:var(--sa-ok) !important; } .sa-fill-ok { background:var(--sa-ok); }
.sa-tone-warn { color:var(--sa-warn) !important; } .sa-fill-warn { background:var(--sa-warn); }
.sa-tone-bad { color:var(--sa-bad) !important; } .sa-fill-bad { background:var(--sa-bad); }

.sa-list { border:1px solid var(--sa-line); border-radius:10px; overflow:hidden; margin:.4rem 0 .8rem; }
.sa-row { display:flex; align-items:center; gap:.75rem; padding:.7rem .9rem; background:var(--sa-surface);
  border-bottom:1px solid var(--sa-line); color:var(--sa-ink); font-size:.94rem; }
.sa-row:last-child { border-bottom:0; }
.sa-dot { width:8px; height:8px; border-radius:50%; flex:none; }
.sa-row__main { flex:1; min-width:0; }
.sa-row__sub { color:var(--sa-muted); font-size:.84rem; }

.sa-dialog-head { border-top:3px solid var(--sa-tone, var(--sa-accent)); margin:-.25rem 0 1.1rem; padding:.9rem 0 .2rem; }
.sa-dialog-head h2 { margin:0 !important; padding:0 !important; font-size:1.35rem !important; }
.sa-dialog-head p { margin:.3rem 0 0 !important; color:var(--sa-muted) !important; font-size:.94rem; }

.sa-hero { padding:1rem 0; }
[class*="st-key-sa_narrow"] { max-width:640px; margin:0 auto; width:100%; }
.sa-hero h1 { margin:.6rem 0 0 !important; padding:0 !important; font-size:clamp(2.1rem,4.4vw,3.4rem) !important; line-height:1.06 !important; max-width:16ch; }
.sa-hero .sa-lead { font-size:1.08rem; margin-top:1rem; }
/* Hero stage: rendered 3D objects float over the corners of the sample card, on a soft spotlight. */
.sa-stage { position:relative; padding:6.5rem 0 2.2rem; }
.sa-stage::before { content:""; position:absolute; inset:-3rem; pointer-events:none;
  background:radial-gradient(closest-side, color-mix(in srgb, var(--sa-btn) 20%, transparent), transparent); }
.sa-3d { position:absolute; z-index:1; height:auto; pointer-events:none; animation:sa-float 7s ease-in-out infinite; }
.sa-3d--camera { width:180px; bottom:calc(100% - 7.6rem); right:8.5rem; }
@keyframes sa-float { 50% { transform:translateY(-10px) rotate(1.5deg); } }
.sa-portal-img { display:block; width:100%; max-width:170px; height:auto; margin:0 auto; }
.sa-preview { box-shadow:0 18px 48px var(--sa-shadow); margin:0; }
.sa-preview .sa-stat { flex-basis:0; }

/* ── Home motion: one entrance on load; the hero card loops through sample sessions ── */
.sa-grad { background:linear-gradient(100deg, var(--sa-accent) 10%, var(--sa-warn) 90%);
  -webkit-background-clip:text; background-clip:text; color:transparent; }
@keyframes sa-rise { from { opacity:0; transform:translateY(18px); } to { opacity:1; transform:none; } }
@keyframes sa-settle {
  from { opacity:0; transform:perspective(1400px) rotateX(16deg) rotateY(-18deg) translateY(28px) scale(.96); }
  to { opacity:1; transform:none; } }
/* Hero card loop: 4 sample sessions, one per 3.5s slot (14s cycle). In each slot the scan
   sweeps (0-1.5s), the rows flip in, then the slot holds ~1s before the next session. */
@keyframes sa-scan { 0% { transform:translateY(-100%); opacity:1; } 36% { opacity:1; }
  43%, 100% { transform:translateY(290%); opacity:0; } }
@keyframes sa-slot { 0%, 24.9% { opacity:1; visibility:visible; } 25%, 100% { opacity:0; visibility:hidden; } }
/* Visible only inside its slot; the hidden tail covers the per-row stagger so nothing flashes at a swap. */
@keyframes sa-flip { 0%, 10.7% { opacity:0; transform:perspective(400px) rotateX(-90deg); }
  13.9%, 26% { opacity:1; transform:none; } 26.1%, 100% { opacity:0; } }
@keyframes sa-grow { 0%, 1.4% { transform:scaleX(0); } 10%, 100% { transform:none; } }
.sa-hero > * { animation:sa-rise .7s cubic-bezier(.2,.7,.2,1) both; }
.sa-hero > :nth-child(2) { animation-delay:.08s; }
.sa-hero > :nth-child(3) { animation-delay:.16s; }
.sa-preview { position:relative; overflow:hidden; animation:sa-settle 1.1s cubic-bezier(.2,.7,.2,1) .15s both; }
.sa-preview::after { content:""; position:absolute; inset:0 0 auto 0; height:36%; pointer-events:none;
  background:linear-gradient(180deg, transparent, color-mix(in srgb, var(--sa-accent) 16%, transparent));
  border-bottom:2px solid var(--sa-accent); transform:translateY(-100%); opacity:0;
  animation:sa-scan 3.5s ease-in-out infinite; }
.sa-slides { display:grid; }
.sa-slide { grid-area:1 / 1; --d:calc(var(--s, 0) * 3.5s - 14s); animation:sa-slot 14s linear var(--d) infinite; }
.sa-slide:not(:first-child) { visibility:hidden; } /* reduced motion: show only the first session */
.sa-preview .sa-flip { display:inline-block; animation:sa-flip 14s cubic-bezier(.2,.7,.2,1) infinite;
  animation-delay:calc(var(--d) + var(--i, 0) * .22s); }
.sa-preview .sa-meter > span { transform-origin:left; animation:sa-grow 14s cubic-bezier(.2,.7,.2,1) var(--d) infinite; }
/* "backwards", not "both": a held end state would override the hover lift. Selectors match
   the bordered-container rule's specificity so the hover border wins. */
[data-testid="stVerticalBlock"][data-test-scroll-behavior]:is(.st-key-sa_portal_student, .st-key-sa_portal_teacher) {
  animation:sa-rise .7s cubic-bezier(.2,.7,.2,1) .35s backwards;
  transition:transform .2s ease, border-color .2s ease, box-shadow .2s ease; }
[data-testid="stVerticalBlock"][data-test-scroll-behavior].st-key-sa_portal_teacher { animation-delay:.45s; }
[data-testid="stVerticalBlock"][data-test-scroll-behavior]:is(.st-key-sa_portal_student, .st-key-sa_portal_teacher):hover { transform:translateY(-2px);
  border-color:color-mix(in srgb, var(--sa-accent) 45%, var(--sa-line-strong)) !important; box-shadow:0 14px 36px var(--sa-shadow); }
:is(.st-key-sa_portal_student, .st-key-sa_portal_teacher) img { transition:transform .35s ease; }
:is(.st-key-sa_portal_student, .st-key-sa_portal_teacher):hover img { transform:translateY(-5px) rotate(-2deg) scale(1.05); }
:is(.st-key-sa_portal_student, .st-key-sa_portal_teacher) button [data-testid="stIconMaterial"] { transition:transform .18s ease; }
:is(.st-key-sa_portal_student, .st-key-sa_portal_teacher) button:hover [data-testid="stIconMaterial"] { transform:translateX(4px); }
[data-testid="stDialog"] [role="dialog"] { animation:sa-rise .28s cubic-bezier(.2,.7,.2,1) backwards; }

.sa-brand { display:flex; align-items:center; gap:.9rem; text-decoration:none; }
.sa-brand img { height:60px; width:60px; border-radius:14px; object-fit:contain; background:#fff; padding:2px; border:1px solid var(--sa-line); }
.sa-brand span { font-family:'Source Serif 4', Georgia, serif; font-size:2.2rem; font-weight:700; color:var(--sa-ink); letter-spacing:-.01em; }
.sa-footer { margin-top:3.5rem; padding-top:1.1rem; border-top:1px solid var(--sa-line);
  display:flex; align-items:center; justify-content:space-between; gap:1rem; flex-wrap:wrap; }
.sa-footer p { margin:0; color:var(--sa-muted) !important; font-size:.85rem; }
.sa-footer img { height:26px; width:26px; object-fit:contain; vertical-align:middle; margin-left:.45rem; background:#fff; border-radius:6px; padding:1px; }

@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { transition:none !important; animation:none !important; }
  .stApp button:hover { transform:none !important; }
}

/* ── Small screens ────────────────────────────────────────────── */
@media (max-width: 640px) {
  .block-container { padding:3.4rem .9rem 2.5rem !important; }
  /* Rows of short actions stay two to a line instead of stacking. */
  [class*="st-key-sa_actions"] [data-testid="stHorizontalBlock"] { flex-wrap:wrap !important; gap:.5rem !important; }
  [class*="st-key-sa_actions"] [data-testid="stColumn"] { flex:1 1 calc(50% - .5rem) !important; min-width:calc(50% - .5rem) !important; width:auto !important; }
  .stApp h1 { font-size:1.75rem !important; }
  [data-testid="stButton"] > button, [data-testid="stDownloadButton"] > button { min-height:3rem; }
  [data-testid="stDialog"] [role="dialog"] { width:calc(100vw - 1rem) !important; max-width:calc(100vw - 1rem) !important; margin:.5rem !important; }
  .sa-stat { flex-basis:40%; padding:.8rem .85rem; }
  [data-testid="stColumn"]:has(.sa-stage) { display:none; }
  .sa-portal-img { max-width:130px; margin:0; }
  .sa-card { padding:1rem; }
  .sa-brand { gap:.6rem; }
  .sa-brand img { height:44px; width:44px; border-radius:10px; }
  .sa-brand span { font-size:1.55rem; }
  .sa-footer { justify-content:center; text-align:center; }
}
"""


def style_base_layout() -> None:
    """Style Streamlit primitives once so screens and dialogs stay cohesive."""
    # Dialogs render outside .stApp, so every ".stApp <x>" rule also covers them.
    css = (
        _CSS.replace(".stApp ", ':is(.stApp, [data-testid="stDialog"]) ')
        .replace("__TONES__", _tone_css())
    )
    assert "<" not in css, "st.html drops a style block containing '<'"
    st.html(f"<style>{css_variables(is_dark_theme())}{css}</style>")
