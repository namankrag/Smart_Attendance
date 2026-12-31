"""Forgot PIN / password: confirm an emailed code, set a new credential, sign in."""

import re

import streamlit as st

from src.components.dialog_utils import dialog_banner
from src.ui.data_api import DataApiError, data_api_url, request_reset_code, reset_credential


def forgot_credential_button(role: str, on_success) -> None:
    """Render the "Forgot ...?" button. ``on_success(record)`` signs the user in."""
    if not data_api_url():
        return  # Codes are sent and checked by the data API only.
    label = "PIN" if role == "student" else "password"
    if st.button(f"Forgot {label}?", type="tertiary", key=f"btn_forgot_{role}"):
        st.dialog(f"Reset your {label}")(_reset_body)(role, label, on_success)


def _reset_body(role: str, label: str, on_success) -> None:
    dialog_banner(f"Reset your {label}", subtitle="We will email you a code.", theme="purple")
    sent_key = f"reset_code_sent_{role}"

    if st.button(
        "Send a new code" if st.session_state.get(sent_key) else "Email me a code",
        width="stretch",
        key=f"btn_send_reset_{role}",
    ):
        try:
            st.session_state[sent_key] = request_reset_code(role)["email"]
        except DataApiError as exc:
            st.error(str(exc))
    if not st.session_state.get(sent_key):
        return

    st.caption(f"Code sent to {st.session_state[sent_key]}. Check your spam folder too.")
    with st.form(f"reset_form_{role}", border=False):
        code = st.text_input("Code from the email", max_chars=10)
        new = st.text_input(f"New {label}", type="password")
        confirm = st.text_input(f"Confirm new {label}", type="password")
        submitted = st.form_submit_button(
            f"Save new {label} and sign in", type="primary", width="stretch"
        )
    if not submitted:
        return
    if not re.fullmatch(r"[0-9]{6,10}", code.strip()):
        st.error("Enter the code from the email.")
    elif new != confirm:
        st.error(f"The two {label} entries do not match.")
    else:
        try:
            record = reset_credential(role, code.strip(), new)
        except DataApiError as exc:
            st.error(str(exc))
            return
        st.session_state.pop(sent_key, None)
        on_success(record)
        st.rerun()
