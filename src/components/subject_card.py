import html as _html

import streamlit as st


def subject_card(
    name, code, section, stats=None, action_callback=None, footer_callback=None, pct=None
):
    """Card for one subject; ``stats`` is a list of ``(icon, label, value)``.

    The icon is kept in the signature for callers but not drawn: the
    figure and its label carry the meaning on their own. ``pct`` (0-100,
    optional) shows the attendance rate with a meter, toned against the
    75% / 40% thresholds.
    """
    pct_html = meter = ""
    if pct is not None:
        tone = "ok" if pct >= 75 else "warn" if pct >= 40 else "bad"
        pct_html = f'<span class="sa-pct sa-tone-{tone}">{pct:.0f}%</span>'
        meter = (
            f'<div class="sa-meter"><span class="sa-fill-{tone}" '
            f'style="width:{min(100.0, max(0.0, pct)):.0f}%;"></span></div>'
        )
    facts = ""
    if stats:
        facts = '<div class="sa-facts">' + "".join(
            f'<span class="sa-fact"><b>{_html.escape(str(value))}</b>'
            f"{_html.escape(str(label))}</span>"
            for _icon, label, value in stats
        ) + "</div>"

    # One bordered container holds the summary and its buttons, so the
    # actions read as part of this card rather than the next one.
    with st.container(border=True):
        st.html(
            '<div class="sa-card sa-card--bare"><div class="sa-card__head"><div>'
            f'<p class="sa-card__title">{_html.escape(str(name))}</p>'
            '<div class="sa-card__meta">'
            f'<span class="sa-badge">{_html.escape(str(code))}</span>'
            f"<span>Section {_html.escape(str(section))}</span>"
            f"</div></div>{pct_html}</div>"
            f"{meter}{facts}"
            "</div>"
        )

        if action_callback:
            action_callback()

        if footer_callback:
            footer_callback()
