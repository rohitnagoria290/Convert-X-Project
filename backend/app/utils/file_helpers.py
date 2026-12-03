"""Small filesystem and naming helpers."""

from __future__ import annotations

import re
import shutil
import unicodedata
import uuid
from pathlib import Path, PurePosixPath, PureWindowsPath

_SPACES = re.compile(r" +")
_PUNCTUATION_KEPT = "-_.()"
MAX_STEM_LENGTH = 80


def _keep(char: str) -> str:
    """Keep letters, combining marks and digits of any script; whitespace becomes a space.

    Combining marks (Unicode category M) matter: Devanagari vowel signs, Thai tone marks and
    accents are marks, and dropping them garbles the name. Control, format (e.g. bidi override),
    symbol and other punctuation characters are removed.
    """
    if char.isspace():
        return " "
    if char in _PUNCTUATION_KEPT or unicodedata.category(char)[0] in "LMN":
        return char
    return ""


def safe_stem(original_name: str | None, fallback: str = "converted") -> str:
    """Return a filesystem-safe base name derived from a user-supplied filename.

    Only the final path component is considered (both / and \\ separators), the
    extension is dropped, unsafe characters are removed, and the result is
    length-limited. The output is used for the *download* name only; files on
    disk always get random server-generated names.
    """
    name = (original_name or "").replace("\x00", "")
    name = PureWindowsPath(PurePosixPath(name).name).name
    stem = name.rsplit(".", 1)[0] if "." in name else name
    stem = unicodedata.normalize("NFKC", stem)
    stem = _SPACES.sub(" ", "".join(_keep(c) for c in stem)).strip(" .-_")
    return stem[:MAX_STEM_LENGTH].rstrip(" .-_") or fallback


def safe_filename(original_name: str | None, extension: str, suffix: str = "") -> str:
    """Safe download name: <sanitised stem>[suffix].<extension>."""
    ext = extension if extension.startswith(".") else f".{extension}"
    return f"{safe_stem(original_name)}{suffix}{ext.lower()}"


def random_name(extension: str = "") -> str:
    ext = extension if not extension or extension.startswith(".") else f".{extension}"
    return f"{uuid.uuid4().hex}{ext.lower()}"


def human_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{num_bytes} B"


def remove_tree(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


def is_within(base: Path, candidate: Path) -> bool:
    """True if `candidate` resolves to a location inside `base`."""
    try:
        candidate.resolve().relative_to(base.resolve())
    except ValueError:
        return False
    return True
