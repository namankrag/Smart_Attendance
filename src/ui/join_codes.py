"""Join-code validation for links and typed codes."""

import re
from typing import Optional
from urllib.parse import unquote_plus

# Codes come from secrets.token_urlsafe (db.create_subject).
_JOIN_CODE_RE = re.compile(r"[A-Za-z0-9_-]{6,64}")


def validate_join_code(raw: Optional[str]) -> Optional[str]:
    """URL-decode a join code; ``None`` when it is empty or malformed."""
    clean = unquote_plus(str(raw or "")).strip()
    return clean if _JOIN_CODE_RE.fullmatch(clean) else None
