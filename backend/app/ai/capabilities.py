"""What this server can actually do, detected at runtime. Used for honest status reporting."""

from __future__ import annotations

import shutil
import subprocess


def _tesseract_langs() -> list[str]:
    exe = shutil.which("tesseract")
    if not exe:
        return []
    try:
        out = subprocess.run([exe, "--list-langs"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [line.strip() for line in out.splitlines()[1:] if line.strip() and line.strip() != "osd"]


def detect(settings) -> dict:
    langs = _tesseract_langs()
    piper = shutil.which("piper")
    return {
        "ocr": {"engine": "tesseract", "available": bool(langs), "languages": langs},
        "tts": {"piper": bool(piper), "cloud": bool(settings.cloud_configured and settings.cloud_tts_model)},
        "stt": {"cloud": bool(settings.cloud_configured and settings.cloud_transcribe_model),
                "browser": True},  # the browser's own speech API; see the privacy note in the UI
        "libreoffice": bool(shutil.which("soffice") or shutil.which("libreoffice")),
        "ffmpeg": bool(shutil.which("ffmpeg")),
        "malware_scanner": False,  # no scanning engine is integrated; reports never claim malware detection
    }
