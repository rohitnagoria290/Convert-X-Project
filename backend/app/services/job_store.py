"""Temporary, expiring storage for finished conversions.

Layout on disk (never exposed through the API):
    <root>/<random-hex>/in/   uploaded inputs, deleted as soon as the conversion ends
    <root>/<random-hex>/out/  the result, deleted after download or on expiry

The public reference is a separate 256-bit random token, so a download link
reveals nothing about directory names and cannot be enumerated.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Callable

from app.core.exceptions import DownloadExpired, DownloadNotFound
from app.core.security import is_well_formed_token, new_token
from app.utils.file_helpers import is_within, remove_tree

logger = logging.getLogger("convertx")

STALE_DIR_PREFIX = "convertx-"
MAX_TOMBSTONES = 10_000
TOMBSTONE_SECONDS = 3600


@dataclass
class Job:
    conversion_id: str
    workdir: Path
    output_path: Path
    filename: str
    media_type: str
    size: int
    expires_at: float  # epoch seconds


class JobStore:
    def __init__(self, base_dir: Path | None, ttl_seconds: int, clock: Callable[[], float] = time.time) -> None:
        base = base_dir or Path(tempfile.gettempdir())
        base.mkdir(parents=True, exist_ok=True)
        self._sweep_stale_roots(base)
        self.root = Path(tempfile.mkdtemp(prefix=STALE_DIR_PREFIX, dir=base))
        self.ttl = ttl_seconds
        self._clock = clock
        self._jobs: dict[str, Job] = {}
        self._gone: OrderedDict[str, float] = OrderedDict()
        self._lock = Lock()

    # -- workspace management -------------------------------------------------
    def create_workdir(self) -> Path:
        workdir = self.root / uuid.uuid4().hex
        (workdir / "in").mkdir(parents=True)
        (workdir / "out").mkdir()
        return workdir

    def discard_workdir(self, workdir: Path) -> None:
        if is_within(self.root, workdir):
            remove_tree(workdir)

    def discard_inputs(self, workdir: Path) -> None:
        if is_within(self.root, workdir):
            remove_tree(workdir / "in")

    # -- results --------------------------------------------------------------
    def register(self, workdir: Path, output_path: Path, filename: str, media_type: str) -> Job:
        job = Job(
            conversion_id=new_token(),
            workdir=workdir,
            output_path=output_path,
            filename=filename,
            media_type=media_type,
            size=output_path.stat().st_size,
            expires_at=self._clock() + self.ttl,
        )
        with self._lock:
            self._jobs[job.conversion_id] = job
        return job

    def get(self, conversion_id: str) -> Job:
        if not is_well_formed_token(conversion_id):
            raise DownloadNotFound("No download exists for this reference.")
        with self._lock:
            job = self._jobs.get(conversion_id)
            if job is None:
                if conversion_id in self._gone:
                    raise DownloadExpired(
                        "This download is no longer available. Results expire after a short time "
                        "and are removed once downloaded. Please convert the file again."
                    )
                raise DownloadNotFound("No download exists for this reference.")
            if job.expires_at <= self._clock():
                self._drop_locked(conversion_id)
                raise DownloadExpired(
                    "This download has expired and was deleted. Please convert the file again."
                )
            return job

    def discard(self, conversion_id: str) -> None:
        with self._lock:
            self._drop_locked(conversion_id)

    def purge_expired(self) -> int:
        now = self._clock()
        with self._lock:
            expired = [cid for cid, job in self._jobs.items() if job.expires_at <= now]
            for cid in expired:
                self._drop_locked(cid)
            cutoff = now - TOMBSTONE_SECONDS
            while self._gone and next(iter(self._gone.values())) <= cutoff:
                self._gone.popitem(last=False)
        return len(expired)

    def purge_all(self) -> None:
        with self._lock:
            for cid in list(self._jobs):
                self._drop_locked(cid)
        remove_tree(self.root)

    def active_count(self) -> int:
        with self._lock:
            return len(self._jobs)

    # -- internals ------------------------------------------------------------
    def _drop_locked(self, conversion_id: str) -> None:
        job = self._jobs.pop(conversion_id, None)
        if job is None:
            return
        self.discard_workdir(job.workdir)
        self._gone[conversion_id] = self._clock()
        while len(self._gone) > MAX_TOMBSTONES:
            self._gone.popitem(last=False)

    @staticmethod
    def _sweep_stale_roots(base: Path) -> None:
        """Remove leftovers of crashed runs: only our own prefixed dirs, older than an hour."""
        cutoff = time.time() - 3600
        for entry in base.glob(f"{STALE_DIR_PREFIX}*"):
            try:
                if entry.is_dir() and not entry.is_symlink() and entry.stat().st_mtime < cutoff:
                    shutil.rmtree(entry, ignore_errors=True)
            except OSError:
                continue
