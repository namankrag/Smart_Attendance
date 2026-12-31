import hashlib
import logging

import streamlit as st
from PIL import Image

from src.components.dialog_utils import dialog_banner, note
from src.ui.uploads import IMAGE_FORMATS, thumbnail_image

logger = logging.getLogger(__name__)


def _image_hash(img: Image.Image) -> str:
    return hashlib.sha256(img.tobytes()).hexdigest()


def _add_images_to_state(files) -> int:
    """Append thumbnails of new photos to ``attendance_images``; return how many.

    Only downscaled copies stay in the session: full photos would bloat it
    and keep raw images of students in memory longer than needed.
    """
    images = st.session_state.setdefault("attendance_images", [])
    seen = {_image_hash(img) for img in images}
    added_count = 0
    rejected_count = 0

    for f in files:
        try:
            staged = thumbnail_image(Image.open(f, formats=IMAGE_FORMATS))
        except Exception:
            logger.debug("Skipping an unreadable photo", exc_info=True)
            rejected_count += 1
            continue
        digest = _image_hash(staged)
        if digest in seen:
            continue
        images.append(staged)
        seen.add(digest)
        added_count += 1

    if rejected_count:
        # Toast, not st.error: every caller reruns next, which would wipe an inline message.
        st.toast(
            f"{rejected_count} file(s) skipped: not a readable JPG, PNG or WEBP photo.",
            icon=":material/error:",
        )
    return added_count


@st.dialog("Add Classroom Photos", width="large")
def add_photos_dialog():
    dialog_banner(
        "Add photos", subtitle="Upload pictures of the room or take them with the camera.", theme="purple"
    )
    if "attendance_images" not in st.session_state:
        st.session_state.attendance_images = []
    if "photo_tab" not in st.session_state:
        st.session_state.photo_tab = "upload"

    t1, t2 = st.columns(2)
    with t1:
        typ = "primary" if st.session_state.photo_tab == "upload" else "tertiary"
        if st.button("Upload files", type=typ, width="stretch", key="tab_upload"):
            st.session_state.photo_tab = "upload"
            st.rerun(scope="fragment")  # fragment scope: a full rerun closes the dialog
    with t2:
        typ = "primary" if st.session_state.photo_tab == "camera" else "tertiary"
        if st.button("Use camera", type=typ, width="stretch", key="tab_cam"):
            st.session_state.photo_tab = "camera"
            st.rerun(scope="fragment")

    st.markdown("<div style='margin-top:12px'></div>", unsafe_allow_html=True)

    # ── Upload Mode ──
    uploaded_files = None
    if st.session_state.photo_tab == "upload":
        uploaded_files = st.file_uploader(
            "Choose classroom image files",
            type=["jpg", "png", "jpeg", "webp"],
            accept_multiple_files=True,
            key="dialog_upload_files",
            help="Select one or more photos of the classroom to detect student faces.",
        )

        if uploaded_files:
            st.caption(f"**{len(uploaded_files)} file(s) selected for upload**")

            # Show preview thumbnails of selected files
            preview_cols = st.columns(min(4, len(uploaded_files)))
            for p_idx, f in enumerate(uploaded_files[:8]):
                try:
                    thumb_img = Image.open(f, formats=IMAGE_FORMATS).convert("RGB")
                    with preview_cols[p_idx % len(preview_cols)]:
                        st.image(
                            thumb_img,
                            width="stretch",
                            caption=getattr(f, "name", f"Image {p_idx + 1}"),
                        )
                except Exception:
                    pass

            if len(uploaded_files) > 8:
                st.caption(f"... and {len(uploaded_files) - 8} more photo(s)")

            st.space()
            if st.button(
                "Save & Add to Workspace",
                type="primary",
                width="stretch",
                key="btn_confirm_upload",
            ):
                added = _add_images_to_state(uploaded_files)
                if added > 0:
                    st.toast(f"Added {added} photo(s) to workspace!")
                else:
                    st.toast("No new photos were added.")
                st.rerun(scope="fragment")

    # ── Camera Mode ──
    if st.session_state.photo_tab == "camera":
        cam_photo = st.camera_input("Take Snapshot", key="dialog_camera_stream")
        if cam_photo:
            added = _add_images_to_state([cam_photo])
            if added > 0:
                st.toast("Photo added.")
                st.rerun(scope="fragment")

    # ── Staged Photos Summary & Preview ──
    staged_count = len(st.session_state.attendance_images)
    if staged_count > 0:
        note(
            f"<b>{staged_count} photo{'s' if staged_count != 1 else ''}</b> ready to scan.",
            "ok",
        )

        with st.expander(f"Review photos ({staged_count})", expanded=False):
            staged_cols = st.columns(4)
            for s_idx, s_img in enumerate(st.session_state.attendance_images):
                with staged_cols[s_idx % 4]:
                    st.image(s_img, width="stretch", caption=f"Photo {s_idx + 1}")
                    if st.button(
                        "Remove", key=f"dlg_del_{s_idx}", width="stretch", type="secondary"
                    ):
                        st.session_state.attendance_images.pop(s_idx)
                        st.rerun(scope="fragment")

            if st.button("Clear All Photos", key="dlg_clear_all", type="secondary"):
                st.session_state.attendance_images = []
                st.rerun(scope="fragment")

    st.divider()

    # ── Action Buttons ──
    col_close, col_save_done = st.columns(2)
    with col_close:
        if st.button(
            "Cancel / Close", type="secondary", width="stretch", key="btn_close_dialog"
        ):
            st.rerun()
    with col_save_done:
        if st.button("Save & Done", type="primary", width="stretch", key="btn_done_dialog"):
            # Automatically save any pending uploaded files if not yet added
            if uploaded_files:
                added = _add_images_to_state(uploaded_files)
                if added > 0:
                    st.toast(f"Saved {added} photo(s) to workspace!")
            st.rerun()
