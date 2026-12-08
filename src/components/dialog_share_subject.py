"""Share a subject's join link / QR code.

The join_code is shown SEPARATELY from the subject_code: subject_code is
the human display code (e.g. CS101), join_code is the unguessable,
URL-safe enrolment secret that goes in ``?join-code=``. Never build a
join link from the subject_code.
"""

import base64
import io
import logging
from urllib.parse import quote

import segno
import streamlit as st

from src.components.dialog_utils import dialog_banner

try:
    from src.database.rest_db import get_subject_join_code
except ImportError:  # pragma: no cover - db agent has not landed yet
    get_subject_join_code = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)


@st.dialog("Share Class Link", width="large")
def share_subject(sub_name: str, sub_code: str, join_code: str | None = None, subject_id=None):
    # Resolve the join code if the caller did not pass it. The db function
    # is assumed to be get_subject_join_code(subject_id) (db agent to
    # confirm); if it cannot be resolved, do not fall back to the
    # subject_code — show that the join code is unavailable instead.
    if not join_code and subject_id is not None and get_subject_join_code is not None:
        try:
            join_code = get_subject_join_code(subject_id)
        except TypeError:
            try:
                join_code = get_subject_join_code(sub_code)
            except Exception:
                logger.exception("get_subject_join_code failed")
                join_code = None
        except Exception:
            logger.exception("get_subject_join_code failed")
            join_code = None

    dialog_banner(
        "Share subject", subtitle=f"Invite students to {sub_name}", theme="purple"
    )

    # Determine base domain dynamically if available, otherwise default
    base_url = "https://attend-dev.streamlit.app"
    try:
        # Check if custom base url is specified in secrets
        if "APP_URL" in st.secrets:
            base_url = st.secrets["APP_URL"].rstrip("/")
    except Exception:
        pass

    join_url = f"{base_url}/?join-code={quote(join_code, safe='')}" if join_code else None

    # ── Coloured QR code (only when a real join code exists) ──
    qr_b64 = None
    if join_url:
        qr = segno.make(join_url, error="h")
        out = io.BytesIO()
        # Black on white in both themes: the most reliable contrast for phone scanners.
        qr.save(out, kind="png", scale=12, border=3, dark="#17191c", light="#ffffff")
        qr_b64 = base64.b64encode(out.getvalue()).decode()

    col1, col2 = st.columns([1.1, 1], gap="medium")

    with col1:
        st.caption("JOIN LINK")
        if join_url:
            st.code(join_url, language="text")
        else:
            st.warning(
                "This subject has no join code yet. Recreate the subject or contact support."
            )

        st.caption("JOIN CODE")
        if join_code:
            st.code(join_code, language="text")
        else:
            st.caption("Join code unavailable.")

        st.caption("SUBJECT CODE")
        st.code(sub_code, language="text")
        st.caption(
            "The subject code names the class. Only the join code enrolls students."
        )

    with col2:
        st.caption("SCAN TO JOIN")
        if qr_b64:
            st.html(
                '<div style="display:flex;justify-content:center;">'
                f'<img src="data:image/png;base64,{qr_b64}" alt="QR code for the join link" '
                'style="display:block;width:220px;max-width:100%;height:auto;border-radius:10px;'
                'border:1px solid var(--sa-line);" /></div>'
            )
            st.caption("Students point their phone camera at the code to open the link.")
        else:
            st.caption("QR code unavailable without a join code.")
