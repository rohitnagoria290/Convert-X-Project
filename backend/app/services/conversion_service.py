"""Runs conversions: validates uploads, executes the work off the event loop,
enforces timeout and concurrency limits, and registers the result for download.

Route handlers stay thin; format-specific logic lives in the *_service modules.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, TypeVar

from fastapi import UploadFile

from app.config import Settings
from app.core.exceptions import (
    ConversionFailed,
    ConversionTimeout,
    ConvertXError,
    ServerBusy,
    TooManyFiles,
)
from app.core.validation import SavedUpload, save_upload
from app.schemas.conversion import ConversionResult
from app.services.job_store import JobStore
from app.utils.file_helpers import random_name

logger = logging.getLogger("convertx")
T = TypeVar("T")
QUEUE_WAIT_SECONDS = 10


@dataclass
class ConversionContext:
    """Everything a conversion function needs. Passed to services; contains no request objects."""

    inputs: list[SavedUpload]
    out_dir: Path
    settings: Settings

    @property
    def source(self) -> SavedUpload:
        return self.inputs[0]

    def new_output_path(self, ext: str) -> Path:
        return self.out_dir / random_name(ext)


@dataclass
class ConversionOutput:
    path: Path
    filename: str
    media_type: str
    notes: list[str] = field(default_factory=list)
    stats: dict[str, str | int | float | bool] = field(default_factory=dict)


class ConversionService:
    def __init__(self, settings: Settings, store: JobStore) -> None:
        self.settings = settings
        self.store = store
        self._slots = asyncio.Semaphore(settings.max_concurrent_conversions)

    async def convert(
        self,
        tool_id: str,
        uploads: list[UploadFile],
        allowed: frozenset[str],
        work: Callable[[ConversionContext], ConversionOutput],
        *,
        min_files: int = 1,
        max_files: int = 1,
        check_content: bool = True,
    ) -> ConversionResult:
        """Run a file-producing conversion and return a download reference."""
        workdir = self.store.create_workdir()
        try:
            ctx = await self._prepare(workdir, uploads, allowed, min_files, max_files, check_content)
            output = await self._run_limited(tool_id, work, ctx, workdir)
            self.store.discard_inputs(workdir)
            job = self.store.register(workdir, output.path, output.filename, output.media_type)
        except BaseException:
            self.store.discard_workdir(workdir)
            raise
        return ConversionResult(
            conversion_id=job.conversion_id,
            download_url=f"/api/download/{job.conversion_id}",
            filename=job.filename,
            media_type=job.media_type,
            size_bytes=job.size,
            expires_at=_to_datetime(job.expires_at),
            notes=output.notes,
            stats=output.stats,
        )

    async def inspect(
        self,
        tool_id: str,
        upload: UploadFile,
        allowed: frozenset[str],
        work: Callable[[ConversionContext], T],
        *,
        check_content: bool = True,
    ) -> T:
        """Run a read-only analysis (nothing is kept after the response)."""
        workdir = self.store.create_workdir()
        try:
            ctx = await self._prepare(workdir, [upload], allowed, 1, 1, check_content)
            return await self._run_limited(tool_id, work, ctx, workdir)
        finally:
            self.store.discard_workdir(workdir)

    # -- internals ------------------------------------------------------------
    async def _prepare(self, workdir: Path, uploads: list[UploadFile], allowed: frozenset[str],
                       min_files: int, max_files: int,
                       check_content: bool = True) -> ConversionContext:
        limit = min(max_files, self.settings.max_files_per_request)
        if len(uploads) < min_files:
            raise TooManyFiles(f"Please provide at least {min_files} file{'s' if min_files > 1 else ''}.")
        if len(uploads) > limit:
            raise TooManyFiles(f"Too many files. The limit for this tool is {limit}.")
        saved = [
            await save_upload(upload, workdir / "in", allowed, self.settings.max_upload_bytes, check_content=check_content)
            for upload in uploads
        ]
        return ConversionContext(inputs=saved, out_dir=workdir / "out", settings=self.settings)

    async def _run_limited(self, tool_id: str, work: Callable[[ConversionContext], T],
                           ctx: ConversionContext, workdir: Path) -> T:
        try:
            await asyncio.wait_for(self._slots.acquire(), timeout=QUEUE_WAIT_SECONDS)
        except asyncio.TimeoutError as exc:
            raise ServerBusy("The server is busy converting other files. Please try again shortly.") from exc

        loop = asyncio.get_running_loop()
        future = loop.run_in_executor(None, work, ctx)
        abandoned = False
        try:
            return await asyncio.wait_for(asyncio.shield(future), timeout=self.settings.conversion_timeout_seconds)
        except asyncio.TimeoutError as exc:
            # A Python thread cannot be killed. Answer the user now, but keep the concurrency
            # slot reserved until the thread really finishes so overload cannot build up.
            abandoned = True
            future.add_done_callback(lambda f: self._finish_abandoned(f, workdir))
            raise ConversionTimeout(
                f"The conversion took longer than {self.settings.conversion_timeout_seconds} seconds and was "
                "stopped. Try a smaller file or lower settings."
            ) from exc
        except asyncio.CancelledError:
            # Client disconnected mid-conversion; the shielded thread keeps running.
            abandoned = True
            future.add_done_callback(lambda f: self._finish_abandoned(f, workdir))
            raise
        except ConvertXError:
            raise
        except Exception as exc:  # unexpected library failure: never leak its message
            logger.error("Conversion %s failed with %s", tool_id, type(exc).__name__)
            raise ConversionFailed(
                "The file could not be converted. It may be damaged or use features that are not supported."
            ) from None
        finally:
            if not abandoned:
                self._slots.release()

    def _finish_abandoned(self, future: "asyncio.Future", workdir: Path) -> None:
        if not future.cancelled():
            future.exception()  # mark retrieved so asyncio does not log a warning
        self.store.discard_workdir(workdir)
        self._slots.release()


def _to_datetime(epoch: float) -> datetime:
    return datetime.fromtimestamp(epoch, tz=timezone.utc)
