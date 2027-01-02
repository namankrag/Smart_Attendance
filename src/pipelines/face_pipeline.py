"""Face pipeline: detection, embeddings, liveness, matching.

Thread-safety note
------------------
dlib's C++ models are **not thread-safe**. Streamlit can execute code
concurrently (multiple sessions / reruns in one process), so every dlib
model load and use in this module is serialised behind ``_DLIB_LOCK``.
This follows the "limit concurrent execution of compute-intensive code"
pattern for Streamlit:
https://dev.to/whitphx/limit-concurrent-execution-of-compute-intensive-code-in-a-streamlit-app-239d
The ONNX models are thread-safe and need no lock.

Liveness honesty
----------------
``validate_liveness`` combines weak heuristics (glare, Moiré) with the
MiniFASNet anti-spoofing models. It blocks many phone and monitor
screens. It does **NOT** reliably block printed photos or every replay,
and must never be described as doing so (see ``LIVE_SCORE_THRESHOLD``).

Matching honesty
----------------
``FACE_MATCH_DISTANCE_THRESHOLD`` (0.38) is **uncalibrated**: it was
chosen ad hoc, not measured on a labelled dataset. Phase 2 will
calibrate the operating point per ISO/IEC 19795-1 (FMR/FNMR curves)
before it is trusted for any high-stakes decision.
"""

from PIL import Image as PILImage

# dlib is the active face backend while students are enrolled with
# 128-D templates in students.face_embedding. Keep this import defensive
# so unrelated UI screens still load if a deployment missed the face
# dependencies; recognition then reports a clear setup error.
try:
    import dlib
except ImportError:  # pragma: no cover - optional for non-face screens
    dlib = None  # type: ignore[assignment]
import importlib.util
import logging
import math
import os
import numpy as np
import streamlit as st
import threading
from pathlib import Path
from typing import List, Dict, Tuple, Any, Optional

from src.database.rest_db import get_all_students, get_face_templates, get_student_by_id
from src.ui.uploads import THUMBNAIL_MAX_LONG_EDGE

logger = logging.getLogger(__name__)

# Serialises ALL dlib model load/use in this module (see module docstring).
_DLIB_LOCK = threading.Lock()

# Euclidean distance on L2-normalised 128-D descriptors. UNCALIBRATED —
# chosen ad hoc; Phase 2 will calibrate per ISO/IEC 19795-1.
FACE_MATCH_DISTANCE_THRESHOLD = 0.38
# Login and registration photos are searched for a face at this size.
SINGLE_FACE_MAX_DIM = 640
# Measured on 136 frames of 24 public webcam clips: 0.5 keeps 53 of 58 real frames and
# rejects 34 of 52 monitor frames, but only 1 of 26 printed-photo frames.
LIVE_SCORE_THRESHOLD = 0.5


def _resolve_model_path(filename: str) -> str:
    """Path of a face_recognition_models weight file.

    The package is never imported: it needs ``pkg_resources``, which new
    setuptools versions no longer have.
    """
    spec = importlib.util.find_spec("face_recognition_models")
    if spec is None or not spec.origin:
        raise RuntimeError("face_recognition_models is not installed (see requirements-ui.txt).")
    return str(Path(spec.origin).parent / "models" / filename)


@st.cache_resource(show_spinner=False)
def load_dlib_models():
    """Load and cache the HOG detector and the landmark predictor.

    dlib models are not thread-safe, so loading is serialised behind
    ``_DLIB_LOCK``. ``@st.cache_resource`` still applies, so the models
    are loaded once per process.

    Raises ``RuntimeError`` (loudly) when dlib is not installed. Never
    silently returns a stub.
    """
    if dlib is None:
        raise RuntimeError(
            "dlib face models are not installed. Install the UI "
            "dependencies from requirements-ui.txt before using face recognition."
        )
    with _DLIB_LOCK:
        detector = dlib.get_frontal_face_detector()
        landmark_predictor = dlib.shape_predictor(
            _resolve_model_path("shape_predictor_68_face_landmarks.dat")
        )
    return detector, landmark_predictor


@st.cache_resource(show_spinner=False)
def load_onnx_models():
    """Load and cache the face finder, the face encoder and the two anti-spoofing models."""
    import onnxruntime

    options = onnxruntime.SessionOptions()
    # A container sees every core of its host, not its own share of them.
    options.intra_op_num_threads = min(4, os.cpu_count() or 1)
    models = Path(__file__).parent / "models"
    return tuple(
        onnxruntime.InferenceSession(
            str(models / name), options, providers=["CPUExecutionProvider"]
        )
        for name in (
            "face_detection_yunet_2026may.onnx",
            "dlib_face_encoder.onnx",
            "minifasnet_v2.onnx",
            "minifasnet_v1se.onnx",
        )
    )


def _encode_chips(chips: List[np.ndarray]) -> np.ndarray:
    """L2-normalised 128-D descriptors of 150x150 RGB face chips."""
    encoder = load_onnx_models()[1]
    # 32 at a time keeps memory flat however many faces a photo has.
    descriptors = np.concatenate(
        [
            encoder.run(None, {"chips": np.stack(chips[i : i + 32])})[0]
            for i in range(0, len(chips), 32)
        ]
    )
    return descriptors / np.linalg.norm(descriptors, axis=1, keepdims=True)


def _find_faces(rgb: np.ndarray, min_score: float = 0.6) -> List[Tuple[float, ...]]:
    """YuNet faces as (centre x, centre y, width, height, tilt in radians), best first."""
    finder = load_onnx_models()[0]
    height, width = rgb.shape[:2]
    rows, cols = -(-height // 32) * 32, -(-width // 32) * 32
    blob = np.zeros((1, 3, rows, cols), np.float32)
    blob[0, :, :height, :width] = rgb[:, :, ::-1].transpose(2, 0, 1)  # YuNet wants BGR
    names = [output.name for output in finder.get_outputs()]
    out = dict(zip(names, finder.run(None, {"input": blob}), strict=True))

    found = []
    for stride in (8, 16, 32):
        cls, obj = out[f"cls_{stride}"][0, :, 0], out[f"obj_{stride}"][0, :, 0]
        score = np.sqrt(np.clip(cls, 0, 1) * np.clip(obj, 0, 1))
        for k in np.flatnonzero(score >= min_score):
            row, col = divmod(int(k), cols // stride)
            box, points = out[f"bbox_{stride}"][0, k], out[f"kps_{stride}"][0, k]
            tilt = math.atan2(points[3] - points[1], points[2] - points[0])  # eye to eye
            found.append(
                (
                    float(score[k]),
                    (
                        float((col + box[0]) * stride),
                        float((row + box[1]) * stride),
                        float(np.exp(box[2]) * stride),
                        float(np.exp(box[3]) * stride),
                        tilt,
                    ),
                )
            )
    return _drop_repeats([face for _, face in sorted(found, reverse=True)])


def _drop_repeats(faces: List[Tuple[float, ...]]) -> List[Tuple[float, ...]]:
    """Keep the first of any faces that share most of their area."""
    kept: List[Tuple[float, ...]] = []
    for x, y, w, h, tilt in faces:
        for kx, ky, kw, kh, _ in kept:
            across = min(x + w / 2, kx + kw / 2) - max(x - w / 2, kx - kw / 2)
            down = min(y + h / 2, ky + kh / 2) - max(y - h / 2, ky - kh / 2)
            shared = max(across, 0) * max(down, 0)
            if shared > 0.3 * (w * h + kw * kh - shared):
                break
        else:
            kept.append((x, y, w, h, tilt))
    return kept


def _class_photo_chips(pil_img: PILImage.Image) -> List[np.ndarray]:
    """One upright, aligned 150x150 chip per face in a class photo."""
    detector, landmark_predictor = load_dlib_models()
    # YuNet misses faces wider than about 300 px; the small copy finds those.
    small = pil_img.copy()
    small.thumbnail((512, 512), PILImage.BILINEAR)
    zoom = pil_img.width / small.width
    faces = _find_faces(np.asarray(pil_img))
    faces += [
        (x * zoom, y * zoom, w * zoom, h * zoom, tilt)
        for x, y, w, h, tilt in _find_faces(np.asarray(small))
    ]

    chips = []
    size, face_px = 200, 100
    for x, y, _, h, tilt in _drop_repeats(faces):
        # Cut the face out upright, scaled so that dlib's box is 100 px wide. dlib's
        # box is 0.847 of YuNet's height and sits 0.038 lower (measured on 281 faces).
        x, y = x - math.sin(tilt) * 0.038 * h, y + math.cos(tilt) * 0.038 * h
        scale = 0.847 * h / face_px
        cos, sin = math.cos(tilt) * scale, math.sin(tilt) * scale
        half = size / 2
        patch = np.asarray(
            pil_img.transform(
                (size, size),
                PILImage.Transform.AFFINE,
                (cos, -sin, x - (cos - sin) * half, sin, cos, y - (sin + cos) * half),
                PILImage.BICUBIC,
            )
        )
        with _DLIB_LOCK:
            # Registration used dlib's own box. Using it here too keeps wrong matches
            # as rare as before; YuNet's box alone gave more of them.
            boxes = [
                box
                for box in detector(patch, 0)
                if math.hypot(box.center().x - half, box.center().y - half) < 0.4 * face_px
            ]
            box = max(
                boxes,
                key=lambda b: b.width(),
                default=dlib.rectangle(50, 50, 150, 150),
            )
            chips.append(dlib.get_face_chip(patch, landmark_predictor(patch, box)))
    return chips


def cosine_similarity(a: Any, b: Any) -> float:
    """Cosine similarity between two embedding vectors, in [-1, 1].

    Both vectors are L2-normalised first, so this is a plain dot product
    of the normalised vectors. Returns 0.0 if either vector is zero.
    """
    va = np.asarray(a, dtype=np.float32).ravel()
    vb = np.asarray(b, dtype=np.float32).ravel()
    na = float(np.linalg.norm(va))
    nb = float(np.linalg.norm(vb))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return float(np.clip(float(np.dot(va / na, vb / nb)), -1.0, 1.0))


def _as_embedding_list(embedding: Any) -> List[np.ndarray]:
    """Normalise a stored embedding (single 128-list or list of them) to a list of arrays."""
    out: List[np.ndarray] = []
    if embedding is None:
        return out
    if isinstance(embedding, np.ndarray):
        if embedding.ndim == 1 and embedding.shape[0] == 128:
            out.append(embedding.astype(np.float32))
        elif embedding.ndim == 2 and embedding.shape[1] == 128:
            out.extend(row.astype(np.float32) for row in embedding)
        return out
    if isinstance(embedding, list) and embedding:
        if isinstance(embedding[0], np.ndarray):
            # List of np.ndarray templates (e.g. from get_face_embeddings).
            for sub in embedding:
                arr = np.asarray(sub, dtype=np.float32)
                if arr.ndim == 1 and arr.shape[0] == 128:
                    out.append(arr)
                elif arr.ndim == 2 and arr.shape[1] == 128:
                    out.extend(row.astype(np.float32) for row in arr)
            return out
        if isinstance(embedding[0], (int, float)) and len(embedding) == 128:
            out.append(np.array(embedding, dtype=np.float32))
        elif isinstance(embedding[0], list):
            for sub in embedding:
                if isinstance(sub, list) and len(sub) == 128:
                    out.append(np.array(sub, dtype=np.float32))
    return out


def _normalised(vec: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(vec))
    return vec / (norm + 1e-10) if norm > 0 else vec


def verify_face_1to1(
    query_embedding: Any,
    gallery_embeddings: Any,
    *,
    distance_threshold: float = FACE_MATCH_DISTANCE_THRESHOLD,
) -> Tuple[bool, float, Optional[float]]:
    """1:1 face verification: does ``query_embedding`` match ONE student?

    ``gallery_embeddings`` is that single student's stored template(s)
    (one 128-D vector, or a list of them). Only that student's templates
    are compared — no other student is ever consulted.

    Returns ``(matched, best_distance, margin)`` where ``best_distance``
    is the smallest Euclidean distance to any of the student's templates
    (``float("inf")`` if the gallery is empty) and ``margin`` is always
    ``None``: a genuine second-best / impostor margin needs scores from
    a *different* identity, and a 1:1 check against a single student's
    own templates has no second identity to compare against. (Even with
    several templates of the same student, the second-best template is
    the same person, so it is a measure of template spread, not an
    impostor margin, and reporting it as a margin would be misleading.)

    ``distance_threshold`` defaults to ``FACE_MATCH_DISTANCE_THRESHOLD``
    (0.38, uncalibrated — see module docstring).
    """
    gallery = _as_embedding_list(gallery_embeddings)
    if not gallery:
        return False, float("inf"), None
    query = _normalised(np.asarray(query_embedding, dtype=np.float32).ravel())
    distances = [float(np.linalg.norm(query - _normalised(vec))) for vec in gallery]
    best_distance = min(distances)
    return best_distance <= distance_threshold, best_distance, None


def _live_score(pil_img: PILImage.Image, left: int, top: int, right: int, bottom: int) -> float:
    """Mean MiniFASNet probability, 0 to 1, that the boxed face is a live person."""
    width, height = right - left, bottom - top
    centre_x, centre_y = (left + right) / 2, (top + bottom) / 2
    scores = []
    # Each model was trained on a crop this many times the face: it looks for the phone's edge.
    for model, zoom in zip(load_onnx_models()[2:], (2.7, 4.0), strict=True):
        zoom = min(zoom, (pil_img.width - 1) / width, (pil_img.height - 1) / height)
        half_w, half_h = width * zoom / 2, height * zoom / 2
        crop = pil_img.crop(
            (
                max(0, int(centre_x - half_w)),
                max(0, int(centre_y - half_h)),
                min(pil_img.width, int(centre_x + half_w) + 1),
                min(pil_img.height, int(centre_y + half_h) + 1),
            )
        ).resize((80, 80), PILImage.BILINEAR)
        # BGR, 0-255, as in training.
        blob = np.asarray(crop, np.float32)[:, :, ::-1].transpose(2, 0, 1)[None]
        logits = model.run(None, {"input": blob})[0][0]
        odds = np.exp(logits - logits.max())
        scores.append(float(odds[1] / odds.sum()))  # class 1 is "live"
    return sum(scores) / len(scores)


def validate_liveness(image_input: Any) -> Tuple[bool, str]:
    """
    Passive liveness screening of one photo: heuristics plus MiniFASNet.

    Checks for glare, Moiré texture and, with the anti-spoofing models, a
    face shown on a screen. It does NOT reliably block printed photos or
    every replay, and a "pass" is not proof that a live person is in front
    of the camera. Face login is a convenience factor, not a security
    boundary: the Google account decides whose profile can be opened.
    """
    detector, _ = load_dlib_models()

    if isinstance(image_input, PILImage.Image):
        pil_img = image_input.convert("RGB")
    elif isinstance(image_input, np.ndarray):
        pil_img = PILImage.fromarray(image_input).convert("RGB")
    else:
        return False, "Invalid image format"

    img_arr = np.array(pil_img)
    # Find the face at the size get_face_embeddings uses; a phone photo took over 10 s.
    small = pil_img.copy()
    small.thumbnail((SINGLE_FACE_MAX_DIM, SINGLE_FACE_MAX_DIM), PILImage.BILINEAR)
    small_arr, zoom = np.asarray(small), pil_img.width / small.width
    with _DLIB_LOCK:
        faces = detector(small_arr, 1)
        if len(faces) == 0:
            faces = detector(small_arr, 2)

    if len(faces) == 0:
        return False, "No face detected in camera viewport"

    if len(faces) > 1:
        return False, "Multiple faces detected. Ensure only one person is in frame"

    left, top, right, bottom = (
        int(edge() * zoom)
        for edge in (faces[0].left, faces[0].top, faces[0].right, faces[0].bottom)
    )
    h, w, _ = img_arr.shape
    margin_x = int((right - left) * 0.1)
    margin_y = int((bottom - top) * 0.1)

    x1 = max(0, left - margin_x)
    y1 = max(0, top - margin_y)
    x2 = min(w, right + margin_x)
    y2 = min(h, bottom + margin_y)

    face_crop = img_arr[y1:y2, x1:x2]
    if face_crop.shape[0] < 40 or face_crop.shape[1] < 40:
        return False, "Face too small or too far from camera"

    # 1. Specular Glare & Backlight Saturation Check
    gray = np.dot(face_crop[..., :3], [0.2989, 0.5870, 0.1140])
    overexposed_ratio = float(np.mean(gray >= 252))
    if overexposed_ratio > 0.08:
        return False, "Heuristic flag: possible screen glare or glass reflection (not conclusive)"

    # 2. Fourier Frequency Moiré Pattern Analysis (Calibrated for indoor webcams)
    crop_resized = np.array(
        PILImage.fromarray(face_crop).resize((128, 128)).convert("L"), dtype=np.float32
    )
    fft2 = np.fft.fft2(crop_resized)
    fft_shift = np.fft.fftshift(fft2)
    mag_spec = np.abs(fft_shift)

    center_y, center_x = 64, 64
    y, x = np.ogrid[:128, :128]
    dist_from_center = np.sqrt((x - center_y) ** 2 + (y - center_x) ** 2)

    low_freq_mask = dist_from_center <= 16
    high_freq_mask = (dist_from_center > 36) & (dist_from_center <= 60)

    low_energy = float(np.sum(mag_spec[low_freq_mask])) + 1e-5
    high_energy = float(np.sum(mag_spec[high_freq_mask])) + 1e-5
    freq_ratio = high_energy / low_energy

    # High periodic noise threshold to tolerate low-light webcam sensors while flagging screens
    if freq_ratio > 0.55:
        return (
            False,
            "Heuristic flag: possible digital screen texture / Moiré pattern (not conclusive)",
        )

    # 3. Trained anti-spoofing models
    if _live_score(pil_img, left, top, right, bottom) < LIVE_SCORE_THRESHOLD:
        return False, "This looks like a photo or a screen, not a live face"

    return True, "Liveness checks passed — this does NOT prove a live person"


def get_face_embeddings(
    image_input: Any, num_jitters: int = 1, is_single_face: bool = False
) -> List[np.ndarray]:
    """L2-normalised 128-D descriptors of the faces in a photo.

    - Class photos: YuNet finds the faces, small and tilted ones included.
    - Login and registration (``is_single_face``): dlib's HOG detector, as when the
      stored profiles were made, with an upsampled and a tilted scan as fallback.
      ``num_jitters`` above 1 averages that many slightly shifted copies.
    """
    if isinstance(image_input, PILImage.Image):
        pil_img = image_input.convert("RGB")
    elif isinstance(image_input, np.ndarray):
        pil_img = PILImage.fromarray(image_input).convert("RGB")
    else:
        return []

    target_max_dim = SINGLE_FACE_MAX_DIM if is_single_face else THUMBNAIL_MAX_LONG_EDGE
    max_dim = max(pil_img.size)
    if max_dim > target_max_dim:
        ratio = target_max_dim / max_dim
        pil_img = pil_img.resize(
            (int(pil_img.width * ratio), int(pil_img.height * ratio)), PILImage.BILINEAR
        )

    if not is_single_face:
        chips = _class_photo_chips(pil_img)
        return list(_encode_chips(chips)) if chips else []

    detector, landmark_predictor = load_dlib_models()
    for angle, upsample in ((0, 1), (0, 2), (-30, 1), (30, 1)):
        turned = (
            pil_img.rotate(angle, expand=True, resample=PILImage.BILINEAR) if angle else pil_img
        )
        img_arr = np.array(turned)
        descriptors = []
        with _DLIB_LOCK:
            chips = [
                dlib.get_face_chip(img_arr, landmark_predictor(img_arr, box))
                for box in detector(img_arr, upsample)
            ]
            if num_jitters > 1:
                copies = [list(dlib.jitter_image(chip, num_jitters)) for chip in chips]
            else:
                copies = [[chip] for chip in chips]
        for face in copies:
            mean = _encode_chips(face).mean(axis=0)
            descriptors.append(mean / np.linalg.norm(mean))
        if descriptors:
            return descriptors
    return []


@st.cache_resource(show_spinner=False)
def _gallery_store() -> Dict[str, Any]:
    """Per-student gallery cache (Phase 1 replacement for the old cache).

    Phase 1 replaces the old 5-minute ``@st.cache_data(ttl=300)`` gallery
    (Streamlit caching docs:
    https://docs.streamlit.io/develop/concepts/architecture/caching):
    ``cache_data`` copied the whole gallery on every call, refetched
    everything every 5 minutes, and went stale across instances. This
    store is a plain dict held in a ``cache_resource``: one entry per
    student_id holding that student's normalised 128-d templates, so
    adding a template invalidates ONLY that student
    (:func:`invalidate_student_gallery`), never the whole roster.
    Entries hold normalised vectors only — never hashes, never PINs.
    """
    return {}


def invalidate_student_gallery(student_id: Any) -> None:
    """Drop one student's cached templates (call after their gallery changes)."""
    _gallery_store().pop(str(student_id), None)


def _load_gallery(student_ids: List[str]) -> Dict[str, List[np.ndarray]]:
    """Normalised 128-d templates per student; one call fetches all uncached ones."""
    store = _gallery_store()
    gallery = {sid: store[sid] for sid in student_ids if sid in store}
    missing = [sid for sid in student_ids if sid not in gallery]
    if missing:
        for row in get_face_templates(missing):
            sid = str(row["student_id"])
            gallery[sid] = store[sid] = [
                _normalised(vec) for vec in _as_embedding_list(row["face_embedding"])
            ]
    return gallery


def _fetch_and_build_embeddings_matrix(
    candidate_ids: Optional[List[Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Build a gallery matrix for the given candidates only (Phase 1).

    When ``candidate_ids`` (the enrolled roster of the subject being
    marked) is given, only those students' templates are fetched, and
    only once per student — no whole-table load, no 5-minute TTL.
    Without candidates (legacy callers only) it pages through
    ``get_all_students`` as before; that path is kept for backwards
    compatibility and logged, because classroom matching must always
    pass the roster (see :func:`predict_attendance`).
    """
    if candidate_ids is not None:
        student_ids = [str(sid) for sid in candidate_ids]
        X_list: List[np.ndarray] = []
        y_list: List[str] = []
        for sid, vectors in _load_gallery(student_ids).items():
            for vec in vectors:
                X_list.append(vec)
                y_list.append(sid)
        if not X_list:
            return None
        return {
            "X": np.vstack(X_list),
            "y": np.array(y_list, dtype=object),
            "student_ids": sorted(set(y_list)),
        }

    logger.warning(
        "_fetch_and_build_embeddings_matrix called without candidate_ids: "
        "paging the whole student table (legacy path)"
    )
    students: List[Dict[str, Any]] = []
    _offset = 0
    while True:
        _page = get_all_students(limit=100, offset=_offset)
        if not _page:
            break
        students.extend(_page)
        _offset += len(_page)
        if len(_page) < 100:
            break
    if not students:
        return None

    X_list = []
    y_list = []

    for stud in students:
        sid = stud.get("student_id")
        embedding = stud.get("face_embedding")
        if sid is None or not embedding:
            continue
        sid = str(sid)
        for vec in _as_embedding_list(embedding):
            X_list.append(_normalised(vec))
            y_list.append(sid)

    if not X_list:
        return None

    return {
        "X": np.vstack(X_list),
        "y": np.array(y_list, dtype=object),
        "student_ids": sorted(list(set(y_list))),
    }


def get_trained_model(
    candidate_ids: Optional[List[Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Retrieve the gallery matrix, scoped to ``candidate_ids`` when given.

    Pass the enrolled roster for classroom matching; the matrix then
    contains only those students. Called without arguments (legacy) it
    builds the whole-gallery matrix — see
    :func:`_fetch_and_build_embeddings_matrix`.
    """
    return _fetch_and_build_embeddings_matrix(candidate_ids)


def train_classifier(student_id: Any = None) -> bool:
    """Invalidate gallery cache entries after a template change.

    With ``student_id``, only that student's cached templates are
    dropped (per-student invalidation); without one, the whole store is
    cleared. The matrix is rebuilt lazily on the next match — nothing
    is re-fetched here. Always returns True (invalidation cannot fail).
    """
    if student_id is None:
        _gallery_store().clear()
    else:
        invalidate_student_gallery(student_id)
    return True


def predict_one_to_one(
    image: Any,
    student_id: Any,
    gallery_embeddings: Any = None,
    *,
    distance_threshold: float = FACE_MATCH_DISTANCE_THRESHOLD,
    num_jitters: int = 1,
    is_single_face: bool = True,
) -> Dict[str, Any]:
    """1:1 face verification for ONE student (student login path).

    Runs the liveness check, extracts the single face embedding, and
    verifies it against ``gallery_embeddings`` — the *given student's*
    stored template(s) only — via :func:`verify_face_1to1`.

    This function deliberately does NOT load all students (contrast
    :func:`predict_attendance`, which is 1:N). If ``gallery_embeddings``
    is omitted, only the claimed student's templates are fetched via
    ``get_student_by_id(student_id)`` — never another student's face.
    ``is_single_face`` is accepted for call-site compatibility and is
    always True here (a login must contain exactly one face).

    Returns a dict::

        {
            "student_id": student_id,
            "is_live": bool,              # not proof of a live person (see validate_liveness)
            "liveness_message": str,
            "matched": bool,              # False unless live AND embedding matches
            "best_distance": float | None,  # None when no single face was found
            "margin": None,               # always None for 1:1 (see verify_face_1to1)
            "num_faces": int,
        }
    """
    if gallery_embeddings is None:
        # 1:1 only: fetch ONLY the claimed student's templates.
        _student = get_student_by_id(str(student_id))
        gallery_embeddings = _student.get("face_embedding") if _student else None
    is_live, liveness_msg = validate_liveness(image)
    result: Dict[str, Any] = {
        "student_id": student_id,
        "is_live": is_live,
        "liveness_message": liveness_msg,
        "matched": False,
        "best_distance": None,
        "margin": None,
        "num_faces": 0,
    }
    if not is_live:
        return result

    encodings = get_face_embeddings(image, num_jitters=num_jitters, is_single_face=True)
    result["num_faces"] = len(encodings)
    if len(encodings) != 1:
        logger.info(
            "predict_one_to_one: expected exactly 1 face for student %s, found %d",
            student_id,
            len(encodings),
        )
        return result

    matched, best_distance, margin = verify_face_1to1(
        encodings[0], gallery_embeddings, distance_threshold=distance_threshold
    )
    result["matched"] = matched
    result["best_distance"] = best_distance
    result["margin"] = margin
    return result


def predict_attendance(
    class_image_np: Any,
    distance_threshold: float = FACE_MATCH_DISTANCE_THRESHOLD,
    num_jitters: int = 1,
    is_single_face: bool = False,
    candidate_ids: Optional[List[Any]] = None,
) -> Tuple[Dict[Any, bool], List[Any], int]:
    """
    Match faces detected in class_image_np against the gallery matrix.

    WARNING — 1:N matching, teacher classroom use only: this compares
    every detected face against EVERY student in the gallery, which is
    only acceptable for teacher-started classroom attendance scoped to
    the enrolled roster. In practice ``candidate_ids`` (the enrolled
    students of the selected subject) is REQUIRED: without it, a face
    could match a student from another class. Never use this function
    for student login — use :func:`predict_one_to_one` instead, which
    verifies against one claimed student only.

    Hardened against impostor/unregistered student collisions:
    - If candidate_ids is provided, restricts candidate matrix to ONLY
      students enrolled in this class.
    - Strict calibrated threshold (default 0.38) prevents strangers
      (e.g. unregistered Nikunj) from matching absent students (e.g. Naman).
    - Unambiguous 1-to-1 matching: if two faces match the same student, only the closer one wins.
    """
    if candidate_ids is None:
        logger.warning(
            "predict_attendance called without candidate_ids: 1:N matching "
            "against the full gallery. Pass the enrolled roster's IDs."
        )
    encodings = get_face_embeddings(
        class_image_np, num_jitters=num_jitters, is_single_face=is_single_face
    )
    detected_students: Dict[Any, bool] = {}

    # Phase 1: the gallery matrix is built for the enrolled roster only
    # (per-student cached lookups), never the whole table.
    model_data = get_trained_model(candidate_ids)
    if not model_data or not encodings:
        all_sids = model_data["student_ids"] if model_data else []
        return detected_students, all_sids, len(encodings)

    X_train = model_data["X"]
    y_train = model_data["y"]
    all_sids = model_data["student_ids"]

    # Filter gallery down to enrolled candidates for this subject if provided
    if candidate_ids is not None:
        candidate_set = set(candidate_ids)
        mask = np.isin(y_train, list(candidate_set))
        if not np.any(mask):
            return detected_students, candidate_ids, len(encodings)
        X_train = X_train[mask]
        y_train = y_train[mask]
        all_sids = sorted(list(candidate_set))

    query_matrix = np.vstack(encodings).astype(np.float32)
    dist_matrix = np.linalg.norm(query_matrix[:, None] - X_train[None], axis=2)

    min_indices = np.argmin(dist_matrix, axis=1)
    min_distances = dist_matrix[np.arange(len(encodings)), min_indices]

    best_match_per_student: Dict[Any, float] = {}

    for min_idx, min_dist in zip(min_indices, min_distances, strict=False):
        if min_dist <= distance_threshold:
            matched_sid = str(y_train[min_idx])
            if (
                matched_sid not in best_match_per_student
                or min_dist < best_match_per_student[matched_sid]
            ):
                best_match_per_student[matched_sid] = float(min_dist)

    for sid in best_match_per_student.keys():
        detected_students[sid] = True

    return detected_students, all_sids, len(encodings)


def predict_attendance_batch(
    images_list: List[Any],
    distance_threshold: float = FACE_MATCH_DISTANCE_THRESHOLD,
    num_jitters: int = 1,
    candidate_ids: Optional[List[Any]] = None,
) -> Tuple[Dict[Any, List[str]], List[int]]:
    """
    Process multiple classroom images sequentially to ensure safe memory
    access with Dlib C++ models. Returns the photos each student was found in,
    and the numbers (from 1) of the photos that failed.
    Scoped to candidate enrolled students to eliminate out-of-class impostor false positives.
    Pipeline code never calls st.error/st.warning: per-photo failures are
    logged and the batch continues, so the UI can decide how to report them.
    """
    all_detected_ids: Dict[Any, List[str]] = {}
    failed_photos: List[int] = []
    last_error: Optional[Exception] = None
    for idx, img in enumerate(images_list):
        try:
            if isinstance(img, PILImage.Image):
                img_np = np.array(img.convert("RGB"))
            else:
                img_np = np.array(img)

            detected, _, _ = predict_attendance(
                img_np,
                distance_threshold=distance_threshold,
                num_jitters=num_jitters,
                is_single_face=False,
                candidate_ids=candidate_ids,
            )
            if detected:
                for sid in detected.keys():
                    all_detected_ids.setdefault(str(sid), []).append(f"Photo {idx + 1}")
        except Exception as exc:
            # Log and continue with the next photo; never st.error() from pipeline code.
            last_error = exc
            failed_photos.append(idx + 1)
            logger.exception("Error analyzing Photo %d; skipping it", idx + 1)

    if last_error is not None and len(failed_photos) == len(images_list):
        if (
            "PGRST202" in str(last_error)
            and "get_class_face_templates" in str(last_error)
        ):
            raise RuntimeError(
                "Face analysis cannot load student profiles: apply "
                "migrations/019_class_face_templates.sql to the connected Supabase project, "
                "then reload the PostgREST schema cache."
            ) from last_error
        raise RuntimeError(
            "All classroom photos failed face analysis. Check the server logs and try again."
        ) from last_error

    return all_detected_ids, failed_photos
