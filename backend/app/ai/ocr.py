"""Intelligent OCR through the Tesseract command line (no shell, fixed arguments, hard timeouts).

PaddleOCR was evaluated but not added: it pulls in large deep-learning dependencies that do not fit a small
self-hosted server. Tesseract is optional; when it is missing the feature reports itself unavailable.
Handwriting is not supported and low-confidence pages are flagged instead of presented as reliable.
"""

from __future__ import annotations

import csv
import io
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pymupdf

from app.core.exceptions import InvalidFile, InvalidOption, ToolUnavailable
from app.services import pdf_service
from app.services.conversion_service import ConversionContext, ConversionOutput
from app.utils.file_helpers import human_size, safe_filename

MAX_OCR_PAGES = 60
PAGE_TIMEOUT = 90
LOW_CONFIDENCE = 60.0
_LANG = re.compile(r"^[a-z_]{3,12}(\+[a-z_]{3,12}){0,2}$")


def tesseract_path() -> str | None:
    return shutil.which("tesseract")


def installed_languages() -> list[str]:
    exe = tesseract_path()
    if not exe:
        return []
    try:
        out = subprocess.run([exe, "--list-langs"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [x.strip() for x in out.splitlines()[1:] if x.strip() and x.strip() != "osd"]


def validate_language(lang: str) -> str:
    lang = (lang or "eng").strip().lower()
    if not _LANG.match(lang):
        raise InvalidOption("Invalid OCR language code.")
    available = set(installed_languages())
    missing = [p for p in lang.split("+") if p not in available]
    if missing:
        raise InvalidOption(f"OCR language not installed: {', '.join(missing)}. Installed: {', '.join(sorted(available)) or 'none'}.")
    return lang


def _run_page(image_png: Path, workdir: Path, lang: str, want_pdf: bool) -> tuple[Path | None, list[dict]]:
    exe = tesseract_path()
    if not exe:
        raise ToolUnavailable("OCR is not available: Tesseract is not installed on this server.")
    base = workdir / image_png.stem
    cmd = [exe, str(image_png), str(base), "-l", lang, "--psm", "3"] + (["pdf"] if want_pdf else []) + ["tsv"]
    try:
        subprocess.run(cmd, capture_output=True, timeout=PAGE_TIMEOUT, check=True,
                       env={"PATH": "/usr/bin:/usr/local/bin", "OMP_THREAD_LIMIT": "1", "LC_ALL": "C"}, cwd=str(workdir))
    except subprocess.TimeoutExpired:
        raise InvalidFile("OCR of a page took too long and was stopped.") from None
    except (subprocess.CalledProcessError, OSError):
        raise InvalidFile("OCR failed on this file. It may be unreadable or too complex.") from None
    words = []
    tsv = base.with_suffix(".tsv")
    if tsv.exists():
        for row in csv.DictReader(io.StringIO(tsv.read_text("utf8", "ignore")), delimiter="\t", quoting=csv.QUOTE_NONE):
            try:
                conf = float(row["conf"])
            except (KeyError, ValueError):
                continue
            text = (row.get("text") or "").strip()
            if conf >= 0 and text:
                words.append({"text": text, "conf": conf, "x": int(row["left"]), "y": int(row["top"]),
                              "w": int(row["width"]), "h": int(row["height"]),
                              "block": int(row["block_num"]), "par": int(row["par_num"]), "line": int(row["line_num"])})
    pdf = base.with_suffix(".pdf") if want_pdf else None
    return (pdf if pdf and pdf.exists() else None), words


def _page_text(words: list[dict]) -> str:
    lines: dict[tuple[int, int, int], list[str]] = {}
    for w in words:
        lines.setdefault((w["block"], w["par"], w["line"]), []).append(w["text"])
    return "\n".join(" ".join(v) for v in lines.values())


def _confidence(words: list[dict]) -> float | None:
    return round(sum(w["conf"] for w in words) / len(words), 1) if words else None


def ocr(ctx: ConversionContext, lang: str, output: str) -> ConversionOutput:
    if output not in ("searchable_pdf", "text", "json"):
        raise InvalidOption("OCR output must be searchable_pdf, text or json.")
    lang = validate_language(lang)
    src = ctx.source
    tmp = Path(tempfile.mkdtemp(prefix="ocr-", dir=ctx.out_dir))
    pages: list[dict] = []
    merged = pymupdf.open() if output == "searchable_pdf" else None
    try:
        if src.ext == ".pdf":
            doc = pdf_service.open_pymupdf(src.path, ctx.settings.max_pdf_pages)
            total = doc.page_count
            if total > MAX_OCR_PAGES:
                doc.close()
                raise InvalidFile(f"OCR is limited to {MAX_OCR_PAGES} pages per file (this one has {total}).")
            try:
                for number, page in enumerate(doc, 1):
                    existing = page.get_text("text").strip()
                    if len(existing) >= 20:  # already has a text layer: keep it, do not degrade it
                        pages.append({"page": number, "mode": "text-layer", "confidence": None, "text": existing, "words": 0})
                        if merged is not None:
                            merged.insert_pdf(doc, from_page=number - 1, to_page=number - 1)
                        continue
                    png = tmp / f"p{number}.png"
                    page.get_pixmap(dpi=300).save(png)
                    pdf, words = _run_page(png, tmp, lang, merged is not None)
                    pages.append({"page": number, "mode": "ocr", "confidence": _confidence(words),
                                  "text": _page_text(words), "words": len(words), "word_boxes": words})
                    if merged is not None:
                        if pdf is None:
                            raise InvalidFile("OCR did not produce a page.")
                        with pymupdf.open(pdf) as part:
                            merged.insert_pdf(part)
            finally:
                doc.close()
        else:
            from PIL import Image

            with Image.open(src.path) as img:
                if img.width * img.height > ctx.settings.max_image_pixels:
                    raise InvalidFile("This image is too large for OCR.")
                png = tmp / "p1.png"
                img.convert("RGB").save(png)
            pdf, words = _run_page(png, tmp, lang, merged is not None)
            pages.append({"page": 1, "mode": "ocr", "confidence": _confidence(words), "text": _page_text(words),
                          "words": len(words), "word_boxes": words})
            if merged is not None and pdf:
                with pymupdf.open(pdf) as part:
                    merged.insert_pdf(part)
        low = [p["page"] for p in pages if p["mode"] == "ocr" and (p["confidence"] is None or p["confidence"] < LOW_CONFIDENCE)]
        confs = [p["confidence"] for p in pages if p["confidence"] is not None]
        notes = [f"OCR language: {lang}. Tesseract does not read handwriting reliably."]
        if low:
            notes.append(f"Low-confidence or empty OCR on page(s) {', '.join(map(str, low))}. Check these against the original.")
        if all(p["mode"] == "text-layer" for p in pages):
            notes.append("Every page already had selectable text, so nothing needed OCR.")
        stats = {"pages": len(pages), "pages_ocr": sum(p["mode"] == "ocr" for p in pages),
                 "mean_confidence": round(sum(confs) / len(confs), 1) if confs else "n/a", "low_confidence_pages": len(low)}
        stem = safe_filename(src.original_name, "")
        if output == "searchable_pdf":
            out = ctx.new_output_path(".pdf")
            merged.save(out, garbage=3, deflate=True)  # type: ignore[union-attr]
            return ConversionOutput(out, safe_filename(src.original_name, ".pdf", "-searchable"), "application/pdf", notes, stats)
        if output == "text":
            out = ctx.new_output_path(".txt")
            out.write_text("\n\n".join(f"--- Page {p['page']} ---\n{p['text']}" for p in pages), "utf8")
            return ConversionOutput(out, safe_filename(src.original_name, ".txt", "-ocr"), "text/plain; charset=utf-8", notes, stats)
        out = ctx.new_output_path(".json")
        slim = [{"page": p["page"], "mode": p["mode"], "confidence": p["confidence"], "text": p["text"],
                 "words": p.get("word_boxes", [])} for p in pages]
        out.write_text(json.dumps({"language": lang, "pages": slim}, ensure_ascii=False, indent=2), "utf8")
        return ConversionOutput(out, safe_filename(src.original_name, ".json", "-ocr"), "application/json", notes, stats)
    finally:
        if merged is not None:
            merged.close()
        shutil.rmtree(tmp, ignore_errors=True)
