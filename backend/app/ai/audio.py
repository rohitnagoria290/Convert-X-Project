"""File-to-audio (Phase 14) and speech-to-text (Phase 18).

Text-to-speech engines, in order of privacy: Piper (local binary, needs a voice model file set by the operator),
then a cloud adapter that sends the TEXT to the configured provider and therefore needs explicit consent.
Nothing is faked: if neither is available the feature reports exactly why.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from app.ai.errors import AIUnavailable, CloudConsentRequired
from app.core.exceptions import InvalidFile
from app.services.conversion_service import ConversionContext, ConversionOutput
from app.utils.file_helpers import safe_filename

MAX_TTS_CHARS = 20_000


def piper_voice() -> str | None:
    """Piper needs a .onnx voice model; the operator points CONVERTX_PIPER_VOICE at it."""
    voice = os.environ.get("CONVERTX_PIPER_VOICE", "")
    return voice if voice and Path(voice).is_file() else None


def engines(settings, caps: dict) -> dict:
    local = bool(shutil.which("piper")) and piper_voice() is not None
    cloud = bool(caps.get("tts", {}).get("cloud"))
    return {"local_piper": local, "cloud": cloud, "available": local or cloud,
            "reason": "" if (local or cloud) else
            "No text-to-speech engine is set up. Install Piper and set CONVERTX_PIPER_VOICE, or configure a cloud provider with CONVERTX_AI_CLOUD_TTS_MODEL."}


def clean_for_speech(text: str) -> str:
    return " ".join(text.replace("\x00", " ").split())


def piper_tts(text: str, dest: Path) -> None:
    voice = piper_voice()
    exe = shutil.which("piper")
    if not (voice and exe):
        raise AIUnavailable("Local text-to-speech (Piper) is not set up on this server.")
    try:
        subprocess.run([exe, "--model", voice, "--output_file", str(dest)], input=text.encode("utf8"), check=True,
                       capture_output=True, timeout=300)
    except (subprocess.SubprocessError, OSError):
        raise InvalidFile("Local text-to-speech failed for this text.") from None


async def cloud_tts(provider, model: str, text: str, voice: str) -> bytes:
    resp = await provider.raw_post("/audio/speech", json={"model": model, "input": text, "voice": voice or "alloy",
                                                          "response_format": "mp3"})
    if resp.status_code >= 400:
        raise AIUnavailable("The cloud text-to-speech provider rejected the request.")
    return resp.content


async def cloud_transcribe(provider, model: str, filename: str, data: bytes, language: str | None) -> str:
    form = {"model": model}
    if language:
        form["language"] = language
    resp = await provider.raw_post("/audio/transcriptions", data=form, files={"file": (filename, data)})
    if resp.status_code >= 400:
        raise AIUnavailable("The cloud transcription provider rejected the request.")
    return str(resp.json().get("text", "")).strip()


def require_cloud_consent(options) -> None:
    if not options.cloud_consent:
        raise CloudConsentRequired("Cloud speech sends your text or audio to the configured provider. "
                                   "Tick the cloud consent box to continue, or use local speech.")


def local_output(ctx: ConversionContext, text: str, ext: str) -> ConversionOutput:
    out = ctx.new_output_path(".wav")
    piper_tts(text, out)
    return ConversionOutput(out, safe_filename(ctx.source.original_name, ".wav", "-audio"), "audio/wav",
                            ["Generated locally with Piper; your text never left this machine."], {"engine": "piper"})
