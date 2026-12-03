"""AI endpoints. Thin handlers: all logic lives in app.ai.* and every operation goes through the allowlisted registry."""

from __future__ import annotations

import html
import json
import shutil
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Header, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field, ValidationError
from starlette.background import BackgroundTask

from app.ai import accessibility, actions as act, audio, chat, commands, health, naming, ocr as ocr_mod, optimizer
from app.ai import prompts, privacy, quality, share as share_mod
from app.ai.analysis import analyze
from app.ai.errors import AIUnavailable
from app.ai.extract import SUPPORTED, extract
from app.ai.schemas import AIOptions, Task
from app.api.deps import ERROR_RESPONSES
from app.core.exceptions import InvalidOption, ToolUnavailable
from app.core.security import rate_limit
from app.core.validation import save_upload

async def limit_writes(request: Request) -> None:
    """Rate-limit requests that do work. Cheap reads (status, workflow polling) must not eat the budget, or a
    long workflow that is polled every second would be throttled by its own progress checks."""
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        await rate_limit(request)


router = APIRouter(prefix="/ai", tags=["ai"], dependencies=[Depends(limit_writes)], responses=ERROR_RESPONSES)
share_router = APIRouter(prefix="/share", tags=["share"], dependencies=[Depends(limit_writes)])

DOC_EXTS = SUPPORTED
PDF = frozenset({".pdf"})
HEALTH_EXTS = SUPPORTED | {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
AUDIO_EXTS = frozenset({".mp3", ".wav", ".m4a", ".webm", ".ogg", ".mp4"})


# -- dependencies ---------------------------------------------------------------------------------
def get_ai(request: Request):
    runtime = getattr(request.app.state, "ai", None)
    if runtime is None or not runtime.settings.enabled:
        raise AIUnavailable("AI features are turned off on this server. The classic converters still work.")
    return runtime


def ai_options(provider: str = Form("auto"), cloud_consent: bool = Form(False),
               sensitive_cloud_consent: bool = Form(False)) -> AIOptions:
    try:
        return AIOptions(provider=provider, cloud_consent=cloud_consent, sensitive_cloud_consent=sensitive_cloud_consent)
    except ValidationError:
        raise InvalidOption("provider must be auto, local or cloud.") from None


AI = Annotated[object, Depends(get_ai)]
Opts = Annotated[AIOptions, Depends(ai_options)]


def _limits(request: Request):
    s = request.app.state.settings
    return dict(max_pages=s.max_pdf_pages, max_uncompressed=s.max_decompressed_bytes)


def _extract_work(request: Request, max_chars: int | None = None):
    kw = _limits(request)
    if max_chars:
        kw["max_chars"] = max_chars
    return lambda ctx: extract(ctx.source.path, ctx.source.ext, ctx.source.original_name, **kw)


# -- status ---------------------------------------------------------------------------------------
@router.get("/status")
async def status(request: Request):
    """What AI infrastructure is really available. Never contains keys or provider URLs of cloud services."""
    runtime = getattr(request.app.state, "ai", None)
    if runtime is None or not runtime.settings.enabled:
        return {"enabled": False, "message": "AI features are turned off on this server.", "providers": [],
                "capabilities": {}, "recommendation": None}
    providers = []
    for p in (runtime.local, runtime.cloud):
        if p is not None:
            providers.append((await p.health(force=True)).model_dump())
    caps = runtime.caps
    return {
        "enabled": True,
        "providers": providers,
        "cloud_configured": runtime.settings.cloud_configured,
        "capabilities": caps,
        "audio": audio.engines(runtime.settings, caps),
        "recommendation": await runtime.router.recommend(Task.CHAT),
        "actions": {n: {"label": a.label, "needs_ai": a.needs_ai, "available": v[0], "reason": v[1]}
                    for (n, a), v in zip(act.REGISTRY.items(), act.availability(
                        caps, any(p["chat_model_available"] for p in providers)).values())},
        "privacy": "Files are processed temporarily and deleted. Cloud AI is used only when you tick the consent box for a request.",
        "limits": {"max_question_chars": runtime.settings.max_question_chars,
                   "max_files_per_chat": runtime.settings.max_files_per_session},
    }


# -- file understanding ------------------------------------------------------------------------------
@router.post("/analyze")
async def analyze_file(request: Request, runtime: AI, file: UploadFile, options: Opts, summarize: bool = Form(False)):
    conv = request.app.state.conversions
    doc = await conv.inspect("ai-analyze", file, DOC_EXTS, _extract_work(request, runtime.settings.max_extract_chars))
    result = analyze(doc)
    sensitive = bool(result.sensitive_findings)
    if summarize:
        if doc.char_count == 0:
            result.warnings.append("No text to summarise.")
        else:
            try:
                r, info = await runtime.router.chat(Task.SUMMARIZE, prompts.summary_messages(doc.text[:runtime.settings.max_context_chars], result.language),
                                                    options, sensitive=sensitive, max_tokens=600)
                result.ai_summary, result.ai_route = r.text.strip(), info.model_dump()
            except Exception as exc:  # AI is optional here: report why, keep the verified facts
                result.warnings.append(f"AI summary unavailable: {getattr(exc, 'message', 'the model could not be reached')}")
    return {"analysis": result.model_dump(), "naming": naming.suggest(doc, result), "sensitive": sensitive}


@router.post("/naming")
async def smart_naming(request: Request, file: UploadFile):
    """Suggests names only. Nothing is renamed; the user decides."""
    doc = await request.app.state.conversions.inspect("ai-naming", file, DOC_EXTS, _extract_work(request))
    return naming.suggest(doc, analyze(doc))


# -- chat with files -------------------------------------------------------------------------------
class AskBody(BaseModel):
    question: str = Field(..., max_length=20_000)
    provider: str = "auto"
    cloud_consent: bool = False
    sensitive_cloud_consent: bool = False


@router.post("/chat/sessions", status_code=201)
async def chat_create(runtime: AI):
    sid, token = runtime.sessions.create()
    return {"session_id": sid, "token": token, "ttl_minutes": runtime.settings.session_ttl_minutes,
            "note": "Keep the token private: it is the only key to this chat. Chats live in memory and disappear on expiry or restart."}


@router.post("/chat/{sid}/files")
async def chat_add_file(sid: str, request: Request, runtime: AI, file: UploadFile, options: Opts,
                        x_session_token: str = Header("")):
    session = runtime.sessions.get(sid, x_session_token)
    doc = await request.app.state.conversions.inspect("ai-chat-file", file, DOC_EXTS,
                                                      _extract_work(request, runtime.settings.max_extract_chars))
    return await chat.add_document(session, doc, runtime.router, options, runtime.settings)


@router.post("/chat/{sid}/ask")
async def chat_ask(sid: str, body: AskBody, runtime: AI, x_session_token: str = Header("")):
    session = runtime.sessions.get(sid, x_session_token)
    try:
        options = AIOptions(provider=body.provider, cloud_consent=body.cloud_consent,
                            sensitive_cloud_consent=body.sensitive_cloud_consent)
    except ValidationError:
        raise InvalidOption("provider must be auto, local or cloud.") from None
    return await chat.ask(session, body.question, runtime.router, options, runtime.settings)


@router.get("/chat/{sid}")
async def chat_get(sid: str, runtime: AI, x_session_token: str = Header("")):
    s = runtime.sessions.get(sid, x_session_token)
    return {"documents": list(s.docs.values()), "history": s.history[-runtime.settings.max_history_messages:]}


@router.delete("/chat/{sid}", status_code=204)
async def chat_delete(sid: str, runtime: AI, x_session_token: str = Header("")):
    runtime.sessions.delete(sid, x_session_token)


# -- commands and workflows ----------------------------------------------------------------------------
async def _facts(request: Request, file: UploadFile) -> commands.FileFacts:
    def work(ctx):
        f = commands.FileFacts(name=ctx.source.original_name, ext=ctx.source.ext, size=ctx.source.size)
        if ctx.source.ext in DOC_EXTS:
            try:
                d = extract(ctx.source.path, ctx.source.ext, f.name, **_limits(request))
                f.pages, f.scanned_pages, f.has_text = d.page_count, len(d.scanned_pages), d.char_count > 0
            except Exception:
                pass
        return f
    return await request.app.state.conversions.inspect("ai-facts", file, act.ALL_INPUT_EXTS, work)


@router.post("/commands/plan")
async def command_plan(request: Request, runtime: AI, file: UploadFile, options: Opts, prompt: str = Form(...),
                       use_ai: bool = Form(False)):
    """Turns a request into a validated plan. Nothing runs until the user confirms and starts a workflow."""
    facts = await _facts(request, file)
    plan = await commands.build_plan(prompt, facts, caps=runtime.caps, router=runtime.router, ai_options=options, use_ai=use_ai)
    return {"plan": plan.model_dump(), "file": facts.model_dump(), "examples": commands.examples_for(facts.ext)}


@router.get("/actions")
async def list_actions(runtime: AI):
    avail = act.availability(runtime.caps, False)
    return [{"name": n, "label": a.label, "description": a.description, "inputs": sorted(a.inputs), "needs_ai": a.needs_ai,
             "heavy": a.heavy, "available": avail[n][0] or a.needs_ai, "reason": avail[n][1] if not a.needs_ai else "",
             "params": a.params.model_json_schema().get("properties", {})} for n, a in act.REGISTRY.items()]


async def _start_workflow(request: Request, runtime, file: UploadFile, steps: list[tuple[str, dict]], options: AIOptions):
    store, settings = request.app.state.store, request.app.state.settings
    workdir = store.create_workdir()
    try:
        saved = await save_upload(file, workdir / "in", act.ALL_INPUT_EXTS, settings.max_upload_bytes)
        wid, token = request.app.state.workflows.start(saved, workdir, steps, options)
    except BaseException:
        store.discard_workdir(workdir)
        raise
    return {"workflow_id": wid, "token": token, "poll_url": f"/api/ai/workflows/{wid}"}


@router.post("/workflows", status_code=202)
async def workflow_start(request: Request, runtime: AI, file: UploadFile, options: Opts, steps: str = Form(...)):
    """steps is a JSON list like [{"action":"ocr","params":{}}]. Every action must be in the allowlisted registry."""
    try:
        data = json.loads(steps)
        parsed = [(str(s["action"]), dict(s.get("params") or {})) for s in data]
    except (ValueError, KeyError, TypeError):
        raise InvalidOption("steps must be a JSON list of {action, params} objects.") from None
    return await _start_workflow(request, runtime, file, parsed, options)


@router.get("/workflows/{wid}")
async def workflow_get(wid: str, request: Request, x_session_token: str = Header("")):
    wm = request.app.state.workflows
    return wm.view(wm.get(wid, x_session_token))


@router.post("/workflows/{wid}/cancel")
async def workflow_cancel(wid: str, request: Request, x_session_token: str = Header("")):
    wm = request.app.state.workflows
    return wm.view(wm.cancel(wid, x_session_token))


@router.post("/translate", status_code=202)
async def translate(request: Request, runtime: AI, file: UploadFile, options: Opts, target_language: str = Form(...)):
    """Translation runs as a one-step workflow (poll /ai/workflows/{id})."""
    return await _start_workflow(request, runtime, file, [("translate", {"target_language": target_language})], options)


# -- privacy, health, quality, repair, ocr, optimizer -----------------------------------------------------
@router.post("/privacy/scan")
async def privacy_scan(request: Request, file: UploadFile):
    doc = await request.app.state.conversions.inspect("ai-privacy-scan", file, DOC_EXTS, _extract_work(request))
    findings = privacy.scan(doc)
    return {
        "findings": [{"category": f.category, "preview": f.preview(), "confidence": f.confidence, "where": f.where,
                      "count": f.count} for f in findings],
        "counts": {c: sum(1 for f in findings if f.category == c) for c in sorted({f.category for f in findings})},
        "scanned_pages": doc.scanned_pages,
        "notes": ["Detection uses patterns and checksums (e.g. Aadhaar, card numbers). It can miss items and can flag false positives; review before sharing.",
                  *(["Pages without a text layer cannot be scanned. Run OCR first."] if doc.scanned_pages else []),
                  "Full values are never returned by this endpoint."],
    }


@router.post("/privacy/redact")
async def privacy_redact(request: Request, file: UploadFile, categories: str = Form(...), strip_metadata: bool = Form(True)):
    try:
        p = act.RedactP(categories=[c.strip() for c in categories.split(",") if c.strip()], strip_metadata=strip_metadata)
    except ValidationError:
        raise InvalidOption("Choose at least one valid category.") from None
    env = act.Env(settings=request.app.state.settings)
    return await request.app.state.conversions.convert(
        "ai-redact", [file], act.REGISTRY["redact"].inputs, lambda ctx: act.REGISTRY["redact"].run(env, ctx, p))


@router.post("/health")
async def file_health(request: Request, file: UploadFile):
    s = request.app.state.settings

    def work(ctx):
        return health.analyze_health(ctx.source.path, ctx.source.original_name, ctx.source.ext, max_pages=s.max_pdf_pages,
                                     max_pixels=s.max_image_pixels, max_uncompressed=s.max_decompressed_bytes, max_chars=500_000)
    return await request.app.state.conversions.inspect("ai-health", file, HEALTH_EXTS | {".gif"}, work, check_content=False)


@router.post("/quality")
async def quality_report(request: Request, original: UploadFile, converted: UploadFile):
    conv = request.app.state.conversions
    a = await conv.inspect("ai-quality-a", original, DOC_EXTS, _extract_work(request))
    b = await conv.inspect("ai-quality-b", converted, DOC_EXTS, _extract_work(request))
    return quality.compare(a, b)


@router.post("/repair")
async def repair_file(request: Request, file: UploadFile):
    env = act.Env(settings=request.app.state.settings)
    return await request.app.state.conversions.convert(
        "ai-repair", [file], act.REGISTRY["repair"].inputs, lambda ctx: act.REGISTRY["repair"].run(env, ctx, act.NoParams()),
        check_content=False)


@router.post("/ocr")
async def run_ocr(request: Request, runtime: AI, file: UploadFile, language: str = Form("eng"), output: str = Form("searchable_pdf")):
    if not runtime.caps.get("ocr", {}).get("available"):
        raise ToolUnavailable("Tesseract OCR is not installed on this server.")
    try:
        p = act.OcrP(language=language, output=output)
    except ValidationError:
        raise InvalidOption("output must be searchable_pdf, text or json.") from None
    env = act.Env(settings=request.app.state.settings)
    return await request.app.state.conversions.convert(
        "ai-ocr", [file], act.REGISTRY["ocr"].inputs, lambda ctx: ocr_mod.ocr(ctx, ocr_mod.validate_language(p.language), p.output))


@router.post("/optimize")
async def optimize(request: Request, file: UploadFile, target_kb: int = Form(..., ge=10, le=500_000)):
    return await request.app.state.conversions.convert(
        "ai-optimize", [file], PDF, lambda ctx: optimizer.compress_to_target(ctx, target_kb))


@router.post("/accessibility")
async def access_report(request: Request, file: UploadFile):
    def work(ctx):
        doc = extract(ctx.source.path, ctx.source.ext, ctx.source.original_name, **_limits(request))
        return accessibility.report(ctx.source.path, doc)
    return await request.app.state.conversions.inspect("ai-accessibility", file, frozenset({".pdf", ".docx"}), work)


# -- audio ------------------------------------------------------------------------------------------------
@router.post("/audio/speak")
async def speak(request: Request, runtime: AI, file: UploadFile, options: Opts, voice: str = Form("")):
    """File to speech. Local Piper is preferred; cloud speech sends the text out and needs consent."""
    eng = audio.engines(runtime.settings, runtime.caps)
    if not eng["available"]:
        raise ToolUnavailable(eng["reason"])
    conv, store = request.app.state.conversions, request.app.state.store
    doc = await conv.inspect("ai-audio-extract", file, DOC_EXTS, _extract_work(request, audio.MAX_TTS_CHARS * 2))
    text = audio.clean_for_speech(doc.text)[:audio.MAX_TTS_CHARS]
    if not text:
        raise InvalidOption("No readable text found" + (" (scanned pages need OCR first)." if doc.scanned_pages else "."))
    notes = [] if len(doc.text) <= audio.MAX_TTS_CHARS else [f"Only the first {audio.MAX_TTS_CHARS} characters were read aloud."]
    workdir = store.create_workdir()
    try:
        if eng["local_piper"]:
            out = workdir / "out" / "audio.wav"
            import asyncio
            await asyncio.get_running_loop().run_in_executor(None, audio.piper_tts, text, out)
            name, media, notes = "audio.wav", "audio/wav", notes + ["Generated locally with Piper; the text never left this machine."]
        else:
            audio.require_cloud_consent(options)
            if privacy.has_sensitive(doc) and not options.sensitive_cloud_consent:
                from app.ai.errors import CloudConsentRequired
                raise CloudConsentRequired("This document contains personal data. Confirm separately to send its text to the cloud.")
            out = workdir / "out" / "audio.mp3"
            out.write_bytes(await audio.cloud_tts(runtime.cloud, runtime.settings.cloud_tts_model, text, voice))
            name, media, notes = "audio.mp3", "audio/mpeg", notes + ["Generated by the cloud provider you consented to."]
        base = file.filename.rsplit(".", 1)[0] if file.filename else "document"
        job = store.register(workdir, out, f"{base[:60]}-audio{out.suffix}", media)
    except BaseException:
        store.discard_workdir(workdir)
        raise
    return {"conversion_id": job.conversion_id, "download_url": f"/api/download/{job.conversion_id}", "filename": job.filename,
            "media_type": media, "size_bytes": job.size, "notes": notes}


@router.post("/audio/transcribe")
async def transcribe(request: Request, runtime: AI, file: UploadFile, options: Opts, language: str = Form("")):
    """Speech to text through the configured cloud provider only (no local engine is bundled). Needs consent."""
    if not runtime.caps.get("stt", {}).get("cloud"):
        raise ToolUnavailable("Server-side transcription is not configured. You can use your browser's speech recognition "
                              "in the voice box instead, or type the request.")
    audio.require_cloud_consent(options)
    store, settings = request.app.state.store, request.app.state.settings
    workdir = store.create_workdir()
    try:
        saved = await save_upload(file, workdir / "in", AUDIO_EXTS, min(settings.max_upload_bytes, 25 * 1024 * 1024))
        text = await audio.cloud_transcribe(runtime.cloud, runtime.settings.cloud_transcribe_model, saved.original_name,
                                            saved.path.read_bytes(), language or None)
    finally:
        store.discard_workdir(workdir)
    return {"text": text, "note": "Transcribed by your cloud provider. Check it before use."}


# -- sharing -----------------------------------------------------------------------------------------------
class ShareBody(BaseModel):
    conversion_id: str
    minutes: int = 15
    password: str | None = None


@router.post("/share", status_code=201)
async def create_share(body: ShareBody, request: Request):
    """Creates a temporary link (and QR code) to a finished result. The result is copied, so its normal download still works."""
    job = request.app.state.store.get(body.conversion_id)
    shares: share_mod.ShareStore = request.app.state.shares
    s = shares.create(job.output_path, job.filename, job.media_type, body.minutes, body.password or None)
    runtime = getattr(request.app.state, "ai", None)
    base = (runtime.settings.public_base_url if runtime else "").rstrip("/") or str(request.base_url).rstrip("/")
    url = f"{base}/api/share/{s.token}/page"
    local = any(h in base for h in ("localhost", "127.0.0.1", "[::1]"))
    return {"token": s.token, "url": url, "qr": share_mod.qr_png_data_url(url), "expires_in_minutes": body.minutes,
            "password_protected": s.pw_hash is not None, "filename": s.filename, "size_bytes": s.size,
            "warnings": (["This link points to localhost, so other devices cannot open it. Set CONVERTX_AI_PUBLIC_BASE_URL to your LAN address or domain."] if local else [])
                        + ["Anyone with this link" + (" and password" if s.pw_hash else "") + " can download the file until it expires."]}


@router.delete("/share/{token}", status_code=204)
async def revoke_share(token: str, request: Request):
    request.app.state.shares.revoke(token)


@share_router.get("/{token}")
async def share_info(token: str, request: Request):
    s = request.app.state.shares.info(token)
    return {"filename": s.filename, "size_bytes": s.size, "password_required": s.pw_hash is not None,
            "expires_in_seconds": max(0, int(s.expires - request.app.state.shares._clock()))}


@share_router.get("/{token}/page", response_class=HTMLResponse)
async def share_page(token: str, request: Request):
    s = request.app.state.shares.info(token)
    pw = '<input type="password" name="password" placeholder="Password" required>' if s.pw_hash else ""
    body = (f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>ConvertX share</title><body style='font-family:system-ui;max-width:420px;margin:12vh auto;padding:16px'>"
            f"<h2>{html.escape(s.filename)}</h2><p>{s.size // 1024 + 1} KB. Shared temporarily with ConvertX.</p>"
            f"<form method=post action='/api/share/{html.escape(token)}/download'>{pw}<button>Download</button></form></body>")
    return HTMLResponse(body, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


async def _serve(token: str, password: str | None, request: Request):
    s = request.app.state.shares.open(token, password)
    return FileResponse(s.path, media_type=s.media_type, filename=s.filename,
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})


@share_router.post("/{token}/download")
async def share_download(token: str, request: Request, password: str | None = Form(None)):
    return await _serve(token, password, request)


@share_router.get("/{token}/download", dependencies=[Depends(rate_limit)])
async def share_download_get(token: str, request: Request):
    return await _serve(token, None, request)
