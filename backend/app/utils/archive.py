"""Helper for building ZIP results (split PDFs, PDF pages as images, one CSV per sheet)."""

from __future__ import annotations

import zipfile
from pathlib import Path

from app.core.exceptions import OutputTooLarge
from app.utils.file_helpers import safe_stem


class ZipBuilder:
    """Writes a ZIP with server-chosen member names and a hard cap on total output size."""

    def __init__(self, path: Path, max_bytes: int) -> None:
        self._zip = zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED)
        self._max_bytes = max_bytes
        self._total = 0
        self._names: set[str] = set()

    def __enter__(self) -> "ZipBuilder":
        return self

    def __exit__(self, *exc_info) -> None:
        self._zip.close()

    def _unique(self, name: str) -> str:
        stem, dot, ext = name.rpartition(".")
        if not dot:
            stem, ext = name, ""
        candidate, counter = name, 2
        while candidate.lower() in self._names:
            candidate = f"{stem}-{counter}.{ext}" if ext else f"{stem}-{counter}"
            counter += 1
        self._names.add(candidate.lower())
        return candidate

    def _account(self, size: int) -> None:
        self._total += size
        if self._total > self._max_bytes:
            raise OutputTooLarge("The result is larger than the allowed limit. Try fewer pages or lower settings.")

    def add_bytes(self, name: str, data: bytes) -> None:
        self._account(len(data))
        self._zip.writestr(self._unique(_safe_member(name)), data)

    def add_file(self, name: str, source: Path) -> None:
        self._account(source.stat().st_size)
        self._zip.write(source, self._unique(_safe_member(name)))


def _safe_member(name: str) -> str:
    stem, dot, ext = name.rpartition(".")
    if not dot:
        return safe_stem(name, "file")
    return f"{safe_stem(stem, 'file')}.{ext.lower()}"
