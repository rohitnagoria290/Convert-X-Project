"""Temporary share links with QR codes (Phase 16).

A share owns a private COPY of the result, so it never exposes the conversion's internal directory or its
single-use download link. Links expire, can be password protected (PBKDF2), and are served by random token only.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import os
import secrets
import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

import segno

from app.core.exceptions import ConvertXError, DownloadExpired, DownloadNotFound, InvalidOption

MAX_SHARES = 200
MAX_DOWNLOADS = 20


class SharePasswordRequired(ConvertXError):
    status_code = 401
    code = "share_password_required"


@dataclass
class Share:
    token: str
    path: Path
    filename: str
    media_type: str
    size: int
    expires: float
    pw_salt: bytes | None
    pw_hash: bytes | None
    downloads: int = 0


def _kdf(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 120_000)


class ShareStore:
    def __init__(self, base: Path | None, max_minutes: int, clock=time.time) -> None:
        if base is not None:
            base.mkdir(parents=True, exist_ok=True)
        self.root = Path(tempfile.mkdtemp(prefix="convertx-shares-", dir=base))
        self.max_minutes, self._clock = max_minutes, clock
        self._items: dict[str, Share] = {}
        self._lock = Lock()

    def create(self, src: Path, filename: str, media_type: str, minutes: int, password: str | None) -> Share:
        if not 1 <= minutes <= self.max_minutes:
            raise InvalidOption(f"Choose an expiry between 1 and {self.max_minutes} minutes.")
        if password is not None and not (4 <= len(password) <= 128):
            raise InvalidOption("A share password must be 4 to 128 characters.")
        with self._lock:
            self._purge_locked()
            if len(self._items) >= MAX_SHARES:
                raise InvalidOption("Too many active shares. Please try again later.")
            token = secrets.token_urlsafe(24)
            dest = self.root / secrets.token_hex(16)
            shutil.copyfile(src, dest)
            salt = os.urandom(16) if password else None
            share = Share(token, dest, filename, media_type, dest.stat().st_size, self._clock() + minutes * 60,
                          salt, _kdf(password, salt) if password and salt else None)
            self._items[token] = share
            return share

    def _get_locked(self, token: str) -> Share:
        self._purge_locked()
        share = self._items.get(token)
        if share is None:
            raise DownloadNotFound("This share link does not exist or has expired.")
        return share

    def info(self, token: str) -> Share:
        with self._lock:
            return self._get_locked(token)

    def open(self, token: str, password: str | None) -> Share:
        with self._lock:
            share = self._get_locked(token)
            if share.pw_hash is not None:
                if not password or not hmac.compare_digest(_kdf(password, share.pw_salt or b""), share.pw_hash):
                    raise SharePasswordRequired("A correct password is needed to download this file.")
            if share.downloads >= MAX_DOWNLOADS:
                raise DownloadExpired("This share reached its download limit.")
            share.downloads += 1
            return share

    def revoke(self, token: str) -> None:
        with self._lock:
            share = self._items.pop(token, None)
            if share:
                share.path.unlink(missing_ok=True)

    def purge(self) -> None:
        with self._lock:
            self._purge_locked()

    def _purge_locked(self) -> None:
        now = self._clock()
        for t in [t for t, s in self._items.items() if s.expires <= now]:
            self._items.pop(t).path.unlink(missing_ok=True)

    def purge_all(self) -> None:
        with self._lock:
            for s in self._items.values():
                s.path.unlink(missing_ok=True)
            self._items.clear()
        shutil.rmtree(self.root, ignore_errors=True)


def qr_png_data_url(url: str) -> str:
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="png", scale=6, border=3)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
