"""Text decoding shared by the document and data services."""

from __future__ import annotations

from app.core.exceptions import InvalidFile


def decode_utf8(data: bytes, label: str = "text file") -> str:
    """Strict UTF-8 decoding (a leading BOM is accepted and removed).

    Invalid bytes are never replaced silently: the user is told where the first problem is.
    """
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        line = data[: exc.start].count(b"\n") + 1
        raise InvalidFile(
            f"This {label} is not valid UTF-8 (first problem near line {line}). "
            "Re-save it as UTF-8 and try again."
        ) from None
