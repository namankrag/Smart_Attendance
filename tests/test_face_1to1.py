"""Phase 0 items 5-6, 12: 1:1 face verification, honest liveness wording.
Old code: login was 1:N via predict_attendance
over the whole gallery, with no duplicate check at registration.
"""
import importlib.metadata
import math
import os
import subprocess
import sys
import numpy as np
import pytest
from src.pipelines.face_pipeline import (
    cosine_similarity, verify_face_1to1,
    FACE_MATCH_DISTANCE_THRESHOLD,
)


def _unit(vec):
    a = np.array(vec, dtype=float)
    return a / np.linalg.norm(a)


def test_cosine_similarity_identical_is_one():
    v = [0.1, 0.2, 0.3] + [0.0]*125
    assert cosine_similarity(v, v) == pytest.approx(1.0)
    assert cosine_similarity(v, [-x for x in v]) == pytest.approx(-1.0)


def test_verify_1to1_matches_only_claimed_student():
    gallery = [_unit([0.5]*128), _unit([0.51]*128)]
    query = _unit([0.5]*128)
    matched, dist, margin = verify_face_1to1(query, gallery)
    assert matched is True and dist < FACE_MATCH_DISTANCE_THRESHOLD
    assert margin is None  # 1:1 has no second identity to form a margin
    other = _unit([1.0] + [0.0]*127)
    matched, _, _ = verify_face_1to1(other, gallery)
    assert matched is False


def test_verify_1to1_empty_gallery_fails_closed():
    matched, dist, _ = verify_face_1to1(_unit([0.5]*128), [])
    assert matched is False and math.isinf(dist)


def test_liveness_docstring_is_honest():
    import src.pipelines.face_pipeline as fp
    doc = fp.validate_liveness.__doc__ or ""
    assert "does NOT" in doc or "not reliably" in doc.lower()


@pytest.mark.parametrize("score, expected", [(0.9, True), (0.1, False)])
def test_liveness_uses_the_live_score_not_a_dark_background(monkeypatch, score, expected):
    import src.pipelines.face_pipeline as fp

    class Face:
        def left(self):
            return 30

        def top(self):
            return 20

        def right(self):
            return 70

        def bottom(self):
            return 70

    monkeypatch.setattr(fp, "load_dlib_models", lambda: (lambda *_: [Face()], None))
    monkeypatch.setattr(fp, "_live_score", lambda *_: score)
    image = np.zeros((100, 100, 3), dtype=np.uint8)
    image[15:75, 25:75] = 120

    is_live, message = fp.validate_liveness(image)

    assert is_live is expected, message


def test_face_finder_and_encoder_models():
    """The shipped ONNX files load, and the encoder still gives dlib's own numbers."""
    pytest.importorskip("onnxruntime")
    import src.pipelines.face_pipeline as fp

    x, y = np.meshgrid(np.arange(150), np.arange(150))
    chip = np.stack([x, y, (x * y) % 256], axis=2).astype(np.uint8)
    face = fp._encode_chips([chip] * 33)  # more than one batch
    assert face.shape == (33, 128)
    # From dlib.face_recognition_model_v1 on the same chip, L2-normalised.
    assert face[-1][:4] == pytest.approx([-0.024957, 0.08822, 0.055441, -0.013382], abs=1e-5)
    assert fp._find_faces(np.zeros((100, 130, 3), np.uint8)) == []


def test_live_score_models():
    """The shipped anti-spoofing models load and get the crop and colours they were checked with."""
    pytest.importorskip("onnxruntime")
    from PIL import Image
    import src.pipelines.face_pipeline as fp

    x, y = np.meshgrid(np.arange(150), np.arange(150))
    image = Image.fromarray(np.stack([x, y, (x * y) % 256], axis=2).astype(np.uint8))
    assert fp._live_score(image, 50, 50, 90, 90) == pytest.approx(0.0306, abs=1e-3)


def test_drop_repeats_keeps_the_best_of_each_face():
    import src.pipelines.face_pipeline as fp

    best, repeat, neighbour = (50, 50, 40, 40, 0), (54, 50, 40, 40, 0), (90, 50, 40, 40, 0)
    assert fp._drop_repeats([best, repeat, neighbour]) == [best, neighbour]


def test_face_models_are_found_without_pkg_resources():
    """setuptools dropped pkg_resources, which face_recognition_models imports."""
    code = """
import os, sys
sys.modules["pkg_resources"] = None
from src.pipelines.face_pipeline import _resolve_model_path
assert os.path.exists(_resolve_model_path("shape_predictor_68_face_landmarks.dat"))
"""
    if importlib.metadata.packages_distributions().get("face_recognition_models") is None:
        pytest.skip("face_recognition_models is not installed")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    subprocess.run([sys.executable, "-c", code], cwd=root, check=True)  # noqa: S603
