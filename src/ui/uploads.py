"""Shared rules for uploaded images."""

from PIL import Image

# Classroom photos kept in st.session_state. Class scans use the same limit
# (face_pipeline.get_face_embeddings): larger finds faces further back, but is slower.
THUMBNAIL_MAX_LONG_EDGE = 2048

# Pillow picks a decoder from the file's content, not its name, so a PSD named
# .jpg would reach the PSD decoder. Pass this to every Image.open.
IMAGE_FORMATS = ("JPEG", "PNG", "WEBP")


def thumbnail_image(img: Image.Image) -> Image.Image:
    """RGB copy with its long edge at most ``THUMBNAIL_MAX_LONG_EDGE``."""
    out = img.convert("RGB")
    # LANCZOS keeps small, back-row faces sharper than the default filter.
    out.thumbnail((THUMBNAIL_MAX_LONG_EDGE, THUMBNAIL_MAX_LONG_EDGE), Image.LANCZOS)
    return out
