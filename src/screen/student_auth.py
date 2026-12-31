"""Student session and login helpers. Login is 1:1 only and fails closed."""
import logging
from typing import Any, Dict, Optional, Tuple

import streamlit as st
from PIL import Image

from src.database.auth import validate_pin
from src.database.rest_db import check_login_allowed, record_login_attempt
from src.pipelines.face_pipeline import predict_one_to_one

logger = logging.getLogger(__name__)

# Honest liveness claim (Phase 0 item 12). Do not restore the old
# "strictly rejected" wording: it overstates what the heuristic checks do.
LIVENESS_NOTE = (
    "Liveness checks are heuristic only; printed-photo/replay blocking is "
    "not guaranteed until Phase 2 PAD is deployed and evaluated."
)
GENERIC_LOGIN_ERROR = "Invalid credentials."
GENERIC_LOCKOUT_ERROR = "Too many failed attempts. Please try again later."
REG_VALIDATED_FRAME_KEY = "smartclass_reg_validated_frame"


# ---------------------------------------------------------------------------
# Session helpers
# ---------------------------------------------------------------------------
def _public_student_record(record: Dict[str, Any]) -> Dict[str, Any]:
    """Return only the fields the session may hold.

    Never ``pin_hash``, ``face_embedding`` or ``voice_embedding``.
    """
    return {
        "student_id": str(record["student_id"]),
        "usn": record.get("usn"),
        "name": record.get("name"),
    }


def _set_student_session(record: Dict[str, Any]) -> None:
    st.session_state.camera_active = False
    st.session_state.is_logged_in = True
    st.session_state.user_role = "student"
    st.session_state.student_data = _public_student_record(record)


def clear_student_session() -> None:
    """Clear every student-namespaced session key on logout."""
    for key in list(st.session_state.keys()):
        if (
            key in {
                "student_data",
                "login_type",
                "camera_active",
                "is_logged_in",
                "user_role",
                "show_student_reg",
            }
            or key.startswith("smartclass_")
            or key.startswith("reg_")
            or key.startswith("login_pin_")
            or key.startswith("login_face")
            or key.startswith("modal_face_update")
        ):
            st.session_state.pop(key, None)
    st.session_state["login_type"] = None
    st.session_state["is_logged_in"] = False
    # Phase 1: end the Google session too, when Streamlit supports it.
    logout = getattr(st, "logout", None)
    if callable(logout):
        logout()


# ---------------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------------
def _login_allowed(identifier: str, kind: str) -> Tuple[bool, int]:
    # Unpack: through the data API this is a JSON list, which is always truthy.
    allowed, retry_after = check_login_allowed(identifier, kind=kind)
    return allowed, retry_after


def _record_login_attempt(identifier: str, success: bool, kind: str) -> None:
    record_login_attempt(identifier, kind=kind, success=success)


def _validate_pin(pin: str) -> Tuple[bool, Optional[str]]:
    """Validate a PIN as 4-6 digits."""
    try:
        validate_pin(pin)
    except ValueError as exc:
        return False, str(exc)
    return True, None


def _verify_face_1to1(
    img: Image.Image, student: Dict[str, Any]
) -> Tuple[bool, Optional[int]]:
    """Verify ``img`` against ONLY ``student``'s template; never a 1:N search."""
    kwargs: Dict[str, Any] = {}
    # Reuse the profile already fetched for this login attempt. This keeps
    # verification scoped to the exact claimed row and avoids a second DB read.
    if "face_embedding" in student:
        kwargs["gallery_embeddings"] = student.get("face_embedding")
    result = predict_one_to_one(
        img,
        student.get("student_id"),
        distance_threshold=0.38,
        num_jitters=2,
        is_single_face=True,
        **kwargs,
    )
    return result["matched"], result["num_faces"]
