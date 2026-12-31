"""Phase 2.1 UI regression tests (mocked; no Streamlit server, no network).

Covers: photo staging, join codes, self-hosted fonts (no
@import), cached logo, no time.sleep() after toasts.
"""

import io
import sys
from pathlib import Path
from uuid import UUID

import pytest
from PIL import Image

REPO = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)


def _jpeg(w, h, color="red"):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, format="JPEG")
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Upload ingest (src/ui/uploads.py)
# ---------------------------------------------------------------------------


def test_dialog_add_photo_dedupes_and_keeps_only_thumbnails():
    import streamlit as st
    from src.components.dialog_add_photo import _add_images_to_state

    class FakeUpload:
        def __init__(self, data, name="photo.jpg"):
            self._data = data
            self.name = name
            self._buf = io.BytesIO(data)

        def getvalue(self):
            return self._data

        def read(self, *a):
            return self._buf.read(*a)

        def seek(self, *a):
            return self._buf.seek(*a)

        def tell(self):
            return self._buf.tell()

    st.session_state.clear()
    data = _jpeg(6000, 4000)
    assert _add_images_to_state([FakeUpload(data)]) == 1
    # Same bytes again: deduped, not staged twice.
    assert _add_images_to_state([FakeUpload(data)]) == 0
    assert len(st.session_state["attendance_images"]) == 1
    assert max(st.session_state["attendance_images"][0].size) == 2048  # for back rows


def test_validate_join_code():
    from src.ui.join_codes import validate_join_code

    assert validate_join_code(" abc-123_XYZ ") == "abc-123_XYZ"
    assert validate_join_code("%41bc-123_XYZ") == "Abc-123_XYZ"  # from a link
    for bad in (None, "", "short", "not a code!!", "a" * 65):
        assert validate_join_code(bad) is None


def test_auto_enroll_clears_join_code_param_on_open():
    # The dialog must clear ?join-code as soon as it opens (audit 31):
    # assert on the source — the dialog body clears query params before
    # any lookup, and app.py clears before calling it.
    src = (Path(REPO) / "src/components/dialog_auto_enroll.py").read_text(encoding="utf-8")
    assert "st.query_params.clear()" in src
    assert src.index("st.query_params.clear()") < src.index("join_subject_by_code(clean_code)")


# ---------------------------------------------------------------------------
# Fonts, logo, fragments, no-sleep
# ---------------------------------------------------------------------------
def test_fonts_are_self_hosted_not_imported():
    import tomllib

    config = (Path(REPO) / ".streamlit/config.toml").read_text(encoding="utf-8")
    theme = tomllib.loads(config)["theme"]
    faces = {f["family"].strip("'"): f["url"] for f in theme["fontFaces"]}
    assert set(faces) == {"IBM Plex Sans", "IBM Plex Mono", "Source Serif 4"}
    for url in faces.values():
        assert (Path(REPO) / url.removeprefix("app/")).is_file(), url
    base = (Path(REPO) / "src/ui/base_layout.py").read_text(encoding="utf-8")
    assert "@import url(" not in base


def test_logo_is_cached(monkeypatch):
    from src.ui import images

    # cache_resource stub is an identity decorator; the test asserts the
    # cached entry point exists and degrades on a missing file.
    assert images.cached_logo_base64("/nonexistent/logo.png") == ""
    assert images.cached_logo_base64 is not None


def test_no_time_sleep_after_toasts():
    # Audit 42: time.sleep() after toasts is gone. The only remaining
    # sleep is the bounded retry backoff in config.db_retry_read —
    # never after a toast.
    for path in list(Path(REPO, "src/screen").glob("*.py")) + list(
        Path(REPO, "src/components").glob("*.py")
    ):
        assert "time.sleep" not in path.read_text(encoding="utf-8"), f"time.sleep in {path}"
    assert "time.sleep" in (Path(REPO) / "src/database/config.py").read_text(encoding="utf-8")


def test_style_base_layout_renders_without_import(monkeypatch):
    import streamlit as st
    from src.ui.base_layout import style_base_layout

    seen = []
    monkeypatch.setattr(st, "html", lambda *a, **k: seen.append(a[0] if a else ""))
    style_base_layout()
    assert seen, "style_base_layout should emit html"
    assert all("@import" not in s for s in seen)


def test_teacher_jobs_present_result_uses_dialog(monkeypatch):
    from src.screen import teacher_jobs

    seen = {}
    monkeypatch.setattr(
        teacher_jobs,
        "attend_result",
        lambda df, logs, **k: seen.setdefault("called", (df, logs, k)),
    )
    teacher_jobs.present_attendance_result(
        [{"student_id": "s1", "name": "Asha"}], {"s1": ["Photo 1"]}, "sub-1", "Maths (MPW)", [2]
    )
    df, logs, extra = seen["called"]
    assert extra["subject_name"] == "Maths (MPW)"
    assert extra["failed_photos"] == [2]
    assert UUID(extra["session_id"])
    assert df.iloc[0]["Status"] == "✅ Present"
    assert logs[0]["is_present"] is True


def test_header_uses_cached_logo():
    src = (Path(REPO) / "src/components/header.py").read_text(encoding="utf-8")
    assert "cached_logo_base64" in src


def test_discard_keeps_photos_but_save_clears_them(monkeypatch):
    from unittest.mock import MagicMock

    from src.components import dialog_attend_result as dar

    class State(dict):
        __getattr__ = dict.__getitem__
        __setattr__ = dict.__setitem__

    logs = [{"student_id": "s1", "subject_id": "sub-1", "is_present": True}]
    saved = []
    monkeypatch.setattr(dar, "save_attendance_session",
                        lambda *a, **k: saved.append((a, k)) or {"session_id": "x"})
    for button, photos in (("Discard & Close", ["photo"]), ("Save and Confirm", [])):
        ui = MagicMock(session_state=State(
            attendance_images=["photo"], teacher_data={"teacher_id": "t1"}))
        ui.columns.side_effect = lambda n: [MagicMock() for _ in range(n)]
        ui.button.side_effect = lambda label, chosen=button, **k: label == chosen
        monkeypatch.setattr(dar, "st", ui)
        dar.attend_result(None, logs, "Maths", session_id="x", failed_photos=[2])
        assert ui.session_state["attendance_images"] == photos
        ui.error.assert_not_called()
        assert ui.warning.call_args.args[0].startswith("Photo 2 could not be read")
    assert saved == [(("sub-1", "t1", "face", logs), {"session_id": "x"})]


def test_batch_names_the_photos_that_failed(monkeypatch):
    from src.pipelines import face_pipeline as fp

    def predict(img, **k):
        if img[0] == 0:
            raise ValueError("unreadable")
        return {"s1": True}, [], 1

    monkeypatch.setattr(fp, "predict_attendance", predict)
    assert fp.predict_attendance_batch([[1], [0], [1]]) == ({"s1": ["Photo 1", "Photo 3"]}, [2])
    with pytest.raises(RuntimeError, match="All classroom photos failed"):
        fp.predict_attendance_batch([[0], [0]])


def test_psd_named_as_image_is_rejected_before_decoding():
    from PIL import UnidentifiedImageError

    from src.ui.uploads import IMAGE_FORMATS

    # Minimal valid 1x1 RGB PSD: Pillow opens it unless formats= excludes PSD.
    psd = b"8BPS\x00\x01" + bytes(6) + b"\x00\x03" + b"\x00\x00\x00\x01" * 2
    psd += b"\x00\x08\x00\x03" + bytes(12) + bytes(2) + bytes(3)
    assert Image.open(io.BytesIO(psd)).format == "PSD"
    with pytest.raises(UnidentifiedImageError):
        Image.open(io.BytesIO(psd), formats=IMAGE_FORMATS)


def test_unreadable_photo_is_reported(monkeypatch):
    from src.components import dialog_add_photo

    toasts = []
    monkeypatch.setattr(dialog_add_photo.st, "session_state", {})
    monkeypatch.setattr(dialog_add_photo.st, "toast", lambda msg, **k: toasts.append(msg))
    assert dialog_add_photo._add_images_to_state([io.BytesIO(b"not an image")]) == 0
    assert len(toasts) == 1 and toasts[0].startswith("1 file(s) skipped")


def test_students_sort_by_usn_number():
    from src.components.dialog_session_detail import usn_order

    usns = ["LEGACY-10", "1CS21CS031", "LEGACY-12", None, "legacy-6", "1CS21CS004", "LEGACY-7"]
    assert sorted(usns, key=usn_order) == [
        None, "1CS21CS004", "1CS21CS031", "legacy-6", "LEGACY-7", "LEGACY-10", "LEGACY-12"
    ]
