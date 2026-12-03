"""Workflow engine: runs a validated chain of allowlisted actions as a background job with real progress.

Each job belongs to whoever created it (secret token, hash-compared). A step's output file becomes the next step's
input; the original upload is never modified. The final file is registered in the normal JobStore, so it is
downloaded (and then deleted) exactly like any other result.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import secrets
import time
from dataclasses import dataclass, field, replace
from pathlib import Path

from pydantic import ValidationError

from app.ai import actions as act
from app.ai.errors import SessionNotFound
from app.core.exceptions import ConversionTimeout, ConvertXError, InvalidOption, ServerBusy
from app.core.validation import SavedUpload
from app.services.conversion_service import ConversionContext, ConversionOutput, ConversionService
from app.services.job_store import JobStore

logger = logging.getLogger("convertx")
MAX_STEPS = 8
MAX_JOBS = 200
JOB_TTL_SECONDS = 3600


@dataclass
class StepState:
    action: str
    label: str
    params: dict
    status: str = "pending"  # pending | running | done | failed | cancelled | skipped
    message: str = ""
    notes: list[str] = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    seconds: float | None = None


@dataclass
class Job:
    wid: str
    token_hash: str
    steps: list[StepState]
    created: float
    status: str = "queued"  # queued | running | done | failed | cancelled
    error: str = ""
    result: dict | None = None
    cancel: bool = False
    task: asyncio.Task | None = None


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class WorkflowManager:
    def __init__(self, conversions: ConversionService, store: JobStore, env: act.Env, clock=time.monotonic) -> None:
        self.conversions, self.store, self.env, self._clock = conversions, store, env, clock
        self._jobs: dict[str, Job] = {}

    # -- public -----------------------------------------------------------------------------------
    def start(self, source: SavedUpload, workdir: Path, steps: list[tuple[str, dict]], ai_options=None) -> tuple[str, str]:
        if not steps or len(steps) > MAX_STEPS:
            raise ConvertXError(f"A workflow needs between 1 and {MAX_STEPS} steps.")
        validated: list[tuple[act.Action, act.P]] = []
        ext = source.ext
        for name, params in steps:
            spec = act.REGISTRY.get(name)
            if spec is None:
                raise ConvertXError("That operation is not available.")
            try:
                model = spec.params(**params)
            except ValidationError as exc:
                raise InvalidOption(f"{spec.label}: " + "; ".join(e["msg"] for e in exc.errors()[:2])) from None
            if ext not in spec.inputs:
                raise ConvertXError(f"{spec.label} cannot be applied to a {ext} file at this point.")
            ext = spec.produces(model, ext)
            validated.append((spec, model))
        self._purge()
        if len(self._jobs) >= MAX_JOBS:
            raise ServerBusy("Too many workflows are active. Please try again shortly.")
        wid, token = secrets.token_urlsafe(12), secrets.token_urlsafe(32)
        job = Job(wid, _h(token), [StepState(s.name, s.label, m.model_dump()) for s, m in validated], self._clock())
        self._jobs[wid] = job
        job.task = asyncio.create_task(self._run(job, source, workdir, validated, replace(self.env, ai_options=ai_options)))
        return wid, token

    def get(self, wid: str, token: str) -> Job:
        self._purge()
        job = self._jobs.get(wid)
        if job is None or not hmac.compare_digest(job.token_hash, _h(token or "")):
            raise SessionNotFound("This workflow does not exist or has expired.")
        return job

    def cancel(self, wid: str, token: str) -> Job:
        job = self.get(wid, token)
        if job.status in ("queued", "running"):
            job.cancel = True
        return job

    @staticmethod
    def view(job: Job) -> dict:
        return {"id": job.wid, "status": job.status, "error": job.error, "result": job.result,
                "steps": [s.__dict__ for s in job.steps],
                "completed": sum(1 for s in job.steps if s.status == "done"), "total": len(job.steps)}

    # -- internals --------------------------------------------------------------------------------
    def _purge(self) -> None:
        cutoff = self._clock() - JOB_TTL_SECONDS
        for wid in [w for w, j in self._jobs.items() if j.created < cutoff and j.status not in ("queued", "running")]:
            del self._jobs[wid]

    async def _run(self, job: Job, source: SavedUpload, workdir: Path, steps: list[tuple[act.Action, act.P]],
                   env: act.Env) -> None:
        job.status = "running"
        current = source
        notes_all: list[str] = []
        output: ConversionOutput | None = None
        try:
            for index, (spec, params) in enumerate(steps):
                state = job.steps[index]
                if job.cancel:
                    for rest in job.steps[index:]:
                        rest.status = "cancelled"
                    job.status = "cancelled"
                    return
                state.status, started = "running", self._clock()
                out_dir = workdir / f"step{index}"
                out_dir.mkdir()
                ctx = ConversionContext(inputs=[current], out_dir=out_dir, settings=self.conversions.settings)
                try:
                    if spec.run_async is not None:
                        output = await asyncio.wait_for(spec.run_async(env, ctx, params),
                                                        timeout=self.conversions.settings.conversion_timeout_seconds * 4)
                    else:
                        output = await self.conversions._run_limited(spec.name, lambda c, s=spec, p=params: s.run(env, c, p),
                                                                     ctx, workdir)
                except asyncio.TimeoutError as exc:
                    raise ConversionTimeout("A step took too long and was stopped.") from exc
                state.seconds = round(self._clock() - started, 1)
                state.status, state.notes, state.stats = "done", output.notes, output.stats
                notes_all += [f"{spec.label}: {n}" for n in output.notes]
                current = SavedUpload(path=output.path, original_name=output.filename,
                                      ext=output.path.suffix.lower(), size=output.path.stat().st_size)
            assert output is not None
            self.store.discard_inputs(workdir)
            reg = self.store.register(workdir, output.path, output.filename, output.media_type)
            job.result = {"conversion_id": reg.conversion_id, "download_url": f"/api/download/{reg.conversion_id}",
                          "filename": reg.filename, "media_type": reg.media_type, "size_bytes": reg.size,
                          "notes": notes_all}
            job.status = "done"
        except asyncio.CancelledError:
            job.status = "cancelled"
            self.store.discard_workdir(workdir)
            raise
        except Exception as exc:
            message = exc.message if isinstance(exc, ConvertXError) else None
            if message is None:
                logger.error("Workflow step failed with %s", type(exc).__name__)
                message = "This step failed. The file may be damaged or unsupported."
            for s in job.steps:
                if s.status == "running":
                    s.status, s.message = "failed", message
                elif s.status == "pending":
                    s.status = "skipped"
            job.status, job.error = "failed", message
            self.store.discard_workdir(workdir)
