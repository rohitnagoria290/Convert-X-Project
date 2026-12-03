"""Upload validation: extension allowlists, size limits, MIME and signature checks.

Extensions, MIME types and file signatures are *cheap early filters*. The real
validation is done by the parser that later opens each file (Pillow, pypdf,
openpyxl, csv/json...), which is what turns a corrupt file into a clean 422.
"""

from __future__ import annotations

import zipfile
from dataclasses import dataclass
from pathlib import Path

from fastapi import UploadFile

from app.core.exceptions import FileTooLarge, InvalidFile, UnsupportedFileType
from app.utils.file_helpers import random_name

CHUNK_SIZE = 1024 * 1024
MAX_ZIP_ENTRIES = 10_000

# Browsers and OSes report inconsistent MIME types (CSV is often
# application/vnd.ms-excel on Windows), so this is only used to reject clear mismatches.
_GENERIC_MIME = {"", "application/octet-stream", "binary/octet-stream", "application/x-download"}
_MIME_BY_EXT: dict[str, set[str]] = {
    ".png": {"image/png"},
    ".jpg": {"image/jpeg", "image/pjpeg"},
    ".jpeg": {"image/jpeg", "image/pjpeg"},
    ".webp": {"image/webp"},
    ".bmp": {"image/bmp", "image/x-bmp", "image/x-ms-bmp"},
    ".pdf": {"application/pdf", "application/x-pdf"},
    ".docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/zip",
              "application/x-zip-compressed"},
    ".xlsx": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "application/zip",
              "application/x-zip-compressed"},
    ".csv": {"text/csv", "text/plain", "application/csv", "application/vnd.ms-excel", "text/x-csv"},
    ".txt": {"text/plain"},
    ".json": {"application/json", "text/json", "text/plain"},
}

_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".bmp": (b"BM",),
    ".docx": (b"PK\x03\x04",),
    ".xlsx": (b"PK\x03\x04",),
}
_TEXT_EXTENSIONS = {".csv", ".txt", ".json"}


@dataclass(frozen=True)
class SavedUpload:
    path: Path
    original_name: str
    ext: str
    size: int


def extension_of(filename: str | None) -> str:
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    return "." + name.rsplit(".", 1)[1].lower() if "." in name.strip(".") else ""


def _check_mime(ext: str, content_type: str | None) -> None:
    mime = (content_type or "").split(";")[0].strip().lower()
    if mime in _GENERIC_MIME:
        return
    expected = _MIME_BY_EXT.get(ext)
    if expected is not None and mime not in expected:
        raise UnsupportedFileType(
            f"The file's type ({mime}) does not match its '{ext}' extension.",
            details={"extension": ext, "mime": mime},
        )


def _check_signature(path: Path, ext: str) -> None:
    with path.open("rb") as fh:
        head = fh.read(2048)

    if ext in _TEXT_EXTENSIONS:
        if b"\x00" in head:
            raise InvalidFile(
                "This looks like a binary or non-UTF-8 file (for example UTF-16). "
                "Please save it as plain UTF-8 text and try again."
            )
        return
    if ext == ".pdf":
        if b"%PDF-" not in head:
            raise InvalidFile("This file is not a valid PDF (missing PDF header).")
        return
    if ext == ".webp":
        if not (head[:4] == b"RIFF" and head[8:12] == b"WEBP"):
            raise InvalidFile("This file is not a valid WebP image.")
        return
    signatures = _SIGNATURES.get(ext)
    if signatures and not head.startswith(signatures):
        kind = "Office document" if ext in {".docx", ".xlsx"} else "image"
        hint = " Password-protected or legacy (.doc/.xls) files are not supported." if kind == "Office document" else ""
        raise InvalidFile(f"This file's content does not match a valid '{ext}' {kind}.{hint}")


async def save_upload(upload: UploadFile, dest_dir: Path, allowed: frozenset[str], max_bytes: int, *,
                      check_content: bool = True) -> SavedUpload:
    """Validate and stream one upload to `dest_dir` under a random server-chosen name."""
    original = upload.filename or ""
    ext = extension_of(original)
    if ext not in allowed:
        accepted = ", ".join(sorted(allowed))
        raise UnsupportedFileType(
            f"'{ext or 'no extension'}' files are not accepted here. Accepted types: {accepted}.",
            details={"accepted": sorted(allowed)},
        )
    _check_mime(ext, upload.content_type)

    dest = dest_dir / random_name(ext)
    size = 0
    try:
        with dest.open("wb") as out:
            while chunk := await upload.read(CHUNK_SIZE):
                size += len(chunk)
                if size > max_bytes:
                    raise FileTooLarge(
                        f"The file is larger than the {max_bytes // (1024 * 1024)} MB limit.",
                        details={"max_bytes": max_bytes},
                    )
                out.write(chunk)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    finally:
        await upload.close()

    if size == 0:
        dest.unlink(missing_ok=True)
        raise InvalidFile("The file is empty.")
    try:
        if check_content:  # File Health / Repair opt out: their job is to diagnose files that fail this check
            _check_signature(dest, ext)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return SavedUpload(path=dest, original_name=original, ext=ext, size=size)


def check_zip_container(path: Path, max_uncompressed: int, label: str) -> None:
    """Reject corrupt or zip-bomb-like Office files before handing them to a parser."""
    try:
        with zipfile.ZipFile(path) as zf:
            infos = zf.infolist()
            if len(infos) > MAX_ZIP_ENTRIES:
                raise InvalidFile(f"This {label} file contains too many parts and was rejected for safety.")
            total = sum(info.file_size for info in infos)
            if total > max_uncompressed:
                raise InvalidFile(f"This {label} file expands to an unsafe size and was rejected.")
            for info in infos:
                name = info.filename
                if name.startswith(("/", "\\")) or ".." in name.replace("\\", "/").split("/"):
                    raise InvalidFile(f"This {label} file contains unsafe internal paths and was rejected.")
    except zipfile.BadZipFile as exc:
        raise InvalidFile(f"This is not a valid {label} file (it may be corrupt or password-protected).") from exc
