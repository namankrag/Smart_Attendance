"""Teacher sign-in and registration screens."""

import logging
from typing import Any, Dict, Tuple

import streamlit as st

from src.components.dialog_reset_credential import forgot_credential_button
from src.components.footer import footer_dashboard
from src.components.header import portal_topbar
from src.database.rest_db import (
    authenticate_teacher,
    check_login_allowed,
    data_api_url,
    record_login_attempt,
    request_teacher_account,
)
from src.database.logging_utils import log_exception
from src.ui.data_api import DataApiError

from src.database.db import (
    teacher_login_with_rehash,
    update_teacher_password_hash,
)

from src.database.auth import hash_password

logger = logging.getLogger(__name__)


def _public_teacher_record(teacher: Dict[str, Any]) -> Dict[str, Any]:
    """Only the fields the session may hold — never a password hash."""
    return {
        "teacher_id": str(teacher["teacher_id"]),
        "name": teacher.get("name"),
        "username": teacher.get("username"),
    }


def _set_teacher_session(teacher: Dict[str, Any]) -> None:
    st.session_state.user_role = "teacher"
    st.session_state.teacher_data = _public_teacher_record(teacher)
    st.session_state.is_logged_in = True


def _authenticate_teacher(username: str, password: str):
    """Rate-limit teacher password checks using the shared DB-backed policy."""
    if data_api_url():
        try:
            return authenticate_teacher(username, password), False, "ok", None
        except Exception as exc:
            detail = str(exc).lower()
            if isinstance(exc, DataApiError) and "too many failed attempts" in detail:
                return None, False, "limited", None
            if isinstance(exc, DataApiError) and "invalid credentials" in detail:
                return None, False, "invalid", None
            ref = log_exception(logger, "teacher_login_failed", username=username)
            return None, False, "error", ref
    try:
        allowed, _retry_after = check_login_allowed(username, kind="teacher")
    except Exception:
        ref = log_exception(logger, "teacher_login_rate_limit_check_failed",
                            username=username)
        return None, False, "unavailable", ref
    if not allowed:
        return None, False, "limited", None

    needs_rehash = False
    failed = False
    try:
        result = teacher_login_with_rehash(username, password)
        teacher, needs_rehash = result if result else (None, False)
    except Exception:
        ref = log_exception(logger, "teacher_login_failed", username=username)
        teacher = None
        failed = True
    try:
        record_login_attempt(username, kind="teacher", success=bool(teacher))
    except Exception:
        ref = log_exception(logger, "teacher_login_rate_limit_record_failed",
                            username=username)
        return None, False, "unavailable", ref
    if teacher:
        return teacher, needs_rehash, "ok", None
    return None, False, "error" if failed else "invalid", ref if failed else None


def register_teacher_action(
    username: str, name: str, pwd: str, pwd_confirm: str
) -> Tuple[bool, str]:
    if not username.strip() or not name.strip() or not pwd:
        return False, "All fields are required!"
    if len(pwd) < 6:
        return False, "Password must be at least 6 characters long."
    if pwd != pwd_confirm:
        return False, "Passwords do not match."

    try:
        request_teacher_account(username, pwd, name)
        return True, "Request sent. You can sign in once an administrator approves it."
    except DataApiError as exc:
        return False, str(exc)
    except Exception:
        logger.exception("Teacher registration failed")
        return False, "Registration failed. Please try again."


def teacher_scrn_login():
    if portal_topbar("teacher_login"):
        st.session_state["login_type"] = None
        st.session_state["teacher_login_type"] = "login"
        st.rerun()

    _, form, _ = st.columns([1, 1.5, 1])
    # Form: outside one, tabbing past the "show password" icon loses the password.
    with form, st.form("teacher_login_form", border=False):
        _teacher_login_form()
    with form:
        forgot_credential_button("teacher", _set_teacher_session)
    footer_dashboard()


def _teacher_login_form():
    st.html(
        '<div class="sa-page-head">'
        '<p class="sa-kicker sa-kicker--accent">Teacher portal</p>'
        "<h1>Sign in</h1>"
        '<p class="sa-lead">Use the username and password you registered with.</p></div>'
    )

    username = st.text_input("Username", placeholder="@username", key="teacher_login_user")
    password = st.text_input(
        "Password", type="password", placeholder="Enter Password", key="teacher_login_pwd"
    )

    st.space("small")
    btn1, btn2 = st.columns(2)

    with btn1:
        if st.form_submit_button(
            "Sign in",
            type="primary",
            icon=":material/login:",
            width="stretch",
            key="btn_teacher_login",
        ):
            if username and password:
                teacher, needs_rehash, status, ref = _authenticate_teacher(username, password)
                if status == "limited":
                    st.error("Too many failed sign-in attempts. Please wait and try again.")
                elif status == "unavailable":
                    st.error("Sign-in is unavailable right now. Please try again later.")
                elif status == "error":
                    st.error(f"Login failed. Please try again. (Ref: {ref})")
                elif teacher:
                    if needs_rehash:
                        # Phase 1 carry-over (a): write the new Argon2id
                        # hash back in the same login flow. A failed write
                        # is logged and never blocks the login.
                        try:
                            update_teacher_password_hash(
                                str(teacher["teacher_id"]), hash_password(password)
                            )
                        except Exception:
                            logger.exception("Teacher rehash write-back failed for %s", username)
                    _set_teacher_session(teacher)
                    st.toast(f"Welcome back, {teacher['name']}.")
                    st.rerun()
                else:
                    st.error(
                        "That username and password do not match. New accounts work only "
                        "after an administrator approves them."
                    )
            else:
                st.warning("Enter your username and password.")

    with btn2:
        if st.form_submit_button(
            "Create an account",
            type="secondary",
            icon=":material/person_add:",
            width="stretch",
            key="btn_to_teacher_reg",
        ):
            st.session_state.teacher_login_type = "register"
            st.rerun()


def teacher_scrn_register():
    if portal_topbar("teacher_reg"):
        st.session_state["login_type"] = None
        st.session_state["teacher_login_type"] = "login"
        st.rerun()

    _, form, _ = st.columns([1, 1.5, 1])
    with form, st.form("teacher_register_form", border=False):
        _teacher_register_form()
    footer_dashboard()


def _teacher_register_form():
    st.html(
        '<div class="sa-page-head">'
        '<p class="sa-kicker sa-kicker--accent">Teacher portal</p>'
        "<h1>Create your account</h1>"
        '<p class="sa-lead">Use your @bmsce.ac.in Google account. '
        "An administrator approves new teachers before they can sign in.</p></div>"
    )

    username = st.text_input("Username", placeholder="@username", key="reg_teach_user")
    name = st.text_input("Full Name", placeholder="e.g. Dr. Jane Smith", key="reg_teach_name")
    password = st.text_input(
        "Password", type="password", placeholder="Minimum 6 characters", key="reg_teach_pwd"
    )
    pass_conf = st.text_input(
        "Confirm Password",
        type="password",
        placeholder="Re-enter password",
        key="reg_teach_pwd_confirm",
    )

    st.space("small")
    btn1, btn2 = st.columns(2)

    with btn1:
        if st.form_submit_button(
            "Create account",
            type="primary",
            icon=":material/how_to_reg:",
            width="stretch",
            key="btn_teacher_reg_submit",
        ):
            succ, msg = register_teacher_action(username, name, password, pass_conf)
            if succ:
                st.success(msg)
            else:
                st.error(msg)

    with btn2:
        if st.form_submit_button(
            "I have an account",
            type="secondary",
            icon=":material/login:",
            width="stretch",
            key="btn_back_to_teacher_login",
        ):
            st.session_state.teacher_login_type = "login"
            st.rerun()
