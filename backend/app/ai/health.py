"""File Health Analyzer: every check is a real inspection of the file. This is NOT a virus scanner."""

from __future__ import annotations

import hashlib
import re
import zipfile
from collections import Counter
from pathlib import Path

import pymupdf
from PIL import Image

from app.ai.extract import ExtractedDoc, extract

NO_MALWARE_NOTE = ("No antivirus or malware-scanning engine is installed. 'Suspicious characteristics' are structural "
                   "features that are sometimes abused; their presence is not proof of malware and their absence is "
                   "not proof of safety.")

_PDF_RISK_KEYS = {"/JavaScript": "embedded JavaScript", "/JS": "embedded JavaScript", "/Launch": "launch-program action",
                  "/OpenAction": "action that runs when the file opens", "/EmbeddedFile": "embedded file attachment",
                  "/RichMedia": "embedded rich media", "/XFA": "XFA dynamic form (limited support)", "/URI": "web links"}


def sniff_type(head: bytes) -> str:
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head.startswith(b"BM"):
        return "bmp"
    if head.startswith(b"PK\x03\x04"):
        return "zip"
    if head.startswith((b"\xd0\xcf\x11\xe0",)):
        return "ole"  # legacy .doc/.xls: not supported
    return "text-or-unknown"


def check(name: str, status: str, detail: str) -> dict:
    return {"name": name, "status": status, "detail": detail, "verified": True}


def _pdf_checks(path: Path, max_pages: int, out: list[dict], facts: dict) -> None:
    try:
        doc = pymupdf.open(path)
    except Exception:
        out.append(check("PDF structure", "fail", "The PDF could not be opened by the PDF engine."))
        return
    try:
        if doc.needs_pass or doc.is_encrypted:
            out.append(check("Encryption", "warn", "The PDF is password-protected; ConvertX tools cannot process it."))
            return
        repaired = bool(getattr(doc, "is_repaired", False))
        out.append(check("PDF structure", "warn" if repaired else "ok",
                         "The file's internal index was damaged and had to be rebuilt to open it. Use Repair."
                         if repaired else "The cross-reference structure is intact."))
        facts["pages"] = doc.page_count
        out.append(check("Page count", "warn" if doc.page_count > max_pages else "ok",
                         f"{doc.page_count} page(s)" + (f"; above this server's {max_pages}-page limit." if doc.page_count > max_pages else ".")))
        fonts, not_embedded = set(), set()
        images: Counter = Counter()
        for page in doc:
            for f in page.get_fonts():
                fonts.add(f[3]); (not_embedded.add(f[3]) if f[0] == 0 or f[1] == "n/a" else None)
            for img in page.get_images(full=True):
                images[img[0]] += 1
        out.append(check("Fonts", "warn" if not_embedded else "ok",
                         (f"{len(fonts)} font(s); not embedded: {', '.join(sorted(not_embedded)[:6])}. "
                          "Text may look different on other computers.") if not_embedded else
                         f"{len(fonts)} font(s), all embedded." if fonts else "No fonts used (image-only or empty pages)."))
        seen, dup = {}, 0
        for xref in images:
            try:
                digest = hashlib.md5(doc.extract_image(xref)["image"]).hexdigest()
            except Exception:
                continue
            dup += digest in seen.values()
            seen[xref] = digest
        out.append(check("Duplicate images", "info" if dup else "ok",
                         f"{dup} image(s) are stored more than once; compression can merge them." if dup else "No duplicate images found."))
        meta = {k: v for k, v in (doc.metadata or {}).items() if v}
        out.append(check("Embedded metadata", "info" if meta else "ok",
                         ("Contains: " + ", ".join(f"{k}" for k in meta) + ".") if meta else "No document metadata."))
        flags: set[str] = set()
        for xref in range(1, min(doc.xref_length(), 200_000)):
            try:
                obj = doc.xref_object(xref, compressed=True)
            except Exception:
                continue
            for key, label in _PDF_RISK_KEYS.items():
                if key in obj:
                    flags.add(label)
        risky = flags - {"web links"}
        out.append(check("Suspicious characteristics", "warn" if risky else "ok",
                         ("Found: " + ", ".join(sorted(risky)) + ". " + NO_MALWARE_NOTE) if risky else
                         "None of the commonly abused structures (JavaScript, launch actions, embedded files) were found."))
        no_text = sum(1 for p in doc if not p.get_text("text").strip() and p.get_images())
        if no_text:
            out.append(check("Scanned pages", "info", f"{no_text} page(s) are images without a text layer. OCR is needed to read them."))
    finally:
        doc.close()


def _zip_checks(path: Path, ext: str, max_uncompressed: int, out: list[dict]) -> None:
    try:
        with zipfile.ZipFile(path) as z:
            bad = z.testzip()
            infos = z.infolist()
            total = sum(i.file_size for i in infos)
            names = [i.filename for i in infos]
            out.append(check("Archive integrity", "fail" if bad else "ok",
                             f"Part '{bad}' is damaged." if bad else f"All {len(infos)} parts passed their checksums."))
            ratio = total / max(path.stat().st_size, 1)
            out.append(check("Decompressed size", "warn" if total > max_uncompressed or ratio > 200 else "ok",
                             f"Expands to {total / 1e6:.1f} MB (ratio {ratio:.0f}x)." + (" That is unusually high." if ratio > 200 else "")))
            if any(n.lower().endswith("vbaproject.bin") for n in names):
                out.append(check("Macros", "warn", "Contains a macro (VBA) project. ConvertX never runs macros. " + NO_MALWARE_NOTE))
            ext_links = 0
            for n in names:
                if n.endswith(".rels"):
                    ext_links += len(re.findall(r'TargetMode="External"', z.read(n).decode("utf8", "ignore")))
            out.append(check("External links", "info" if ext_links else "ok",
                             f"{ext_links} link(s) to external resources." if ext_links else "No external references."))
            if ext == ".docx":
                body = z.read("word/document.xml").decode("utf8", "ignore") if "word/document.xml" in names else ""
                if not body:
                    out.append(check("Word document body", "fail", "word/document.xml is missing."))
                elif "<w:ins " in body or "<w:del " in body:
                    out.append(check("Tracked changes", "info", "Contains tracked changes (insertions or deletions)."))
                if any(n.startswith("word/embeddings/") for n in names):
                    out.append(check("Embedded objects", "info", "Contains embedded objects that conversion may drop."))
    except zipfile.BadZipFile:
        out.append(check("Archive integrity", "fail", "The file is not a valid ZIP-based Office document (damaged or wrong type)."))


def _image_checks(path: Path, max_pixels: int, out: list[dict]) -> None:
    try:
        with Image.open(path) as img:
            img.verify()
        with Image.open(path) as img:
            w, h = img.size
            frames = getattr(img, "n_frames", 1)
            out.append(check("Image decoding", "ok", f"{img.format} image, {w}x{h}px, mode {img.mode}."))
            out.append(check("Image size", "warn" if w * h > max_pixels else "ok",
                             f"{w * h / 1e6:.1f} megapixels" + (f"; above the {max_pixels / 1e6:.0f} MP limit." if w * h > max_pixels else ".")))
            if frames > 1:
                out.append(check("Animation", "info", f"{frames} frames; conversions use the first frame only."))
            exif = img.getexif()
            if exif:
                gps = bool(exif.get_ifd(0x8825))
                out.append(check("Embedded metadata", "warn" if gps else "info",
                                 "Contains EXIF data" + (" including GPS location." if gps else ".")))
    except Exception:
        out.append(check("Image decoding", "fail", "The image is damaged or in an unsupported format."))


def analyze_health(path: Path, name: str, ext: str, *, max_pages: int, max_pixels: int, max_uncompressed: int,
                   max_chars: int) -> dict:
    out: list[dict] = []
    facts: dict = {"size_bytes": path.stat().st_size}
    head = path.read_bytes()[:16]
    actual = sniff_type(head)
    expected = {".pdf": "pdf", ".png": "png", ".jpg": "jpg", ".jpeg": "jpg", ".webp": "webp", ".bmp": "bmp",
                ".gif": "gif", ".docx": "zip", ".xlsx": "zip"}.get(ext)
    if path.stat().st_size == 0:
        out.append(check("File size", "fail", "The file is empty."))
    if expected:
        ok = actual == expected
        out.append(check("File signature vs extension", "ok" if ok else "fail",
                         f"Content looks like {actual.upper()}, matching {ext}." if ok else
                         f"The name says {ext} but the content looks like {actual.upper()}. The file may be renamed or damaged."))
    else:
        out.append(check("File signature vs extension", "info", f"Extension {ext or '(none)'}: checked as text."))

    if ext == ".pdf" and actual == "pdf":
        _pdf_checks(path, max_pages, out, facts)
    elif ext in (".docx", ".xlsx") and actual == "zip":
        _zip_checks(path, ext, max_uncompressed, out)
    elif ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"):
        _image_checks(path, max_pixels, out)
    elif ext in (".txt", ".csv", ".json", ".md"):
        data = path.read_bytes()
        try:
            data.decode("utf-8")
            out.append(check("Text encoding", "ok", "Valid UTF-8."))
        except UnicodeDecodeError as exc:
            out.append(check("Text encoding", "fail", f"Not valid UTF-8 (invalid byte at position {exc.start})."))

    # Content-level checks through the same parsers the converters use.
    if not any(c["status"] == "fail" for c in out) and ext in (".pdf", ".docx", ".xlsx", ".txt", ".csv", ".json", ".md"):
        try:
            doc: ExtractedDoc = extract(path, ext, name, max_pages=max_pages, max_uncompressed=max_uncompressed, max_chars=max_chars)
            facts["characters"] = doc.char_count
            out.append(check("Readable content", "ok" if doc.char_count else "warn",
                             f"{doc.char_count:,} characters of text can be read." if doc.char_count else "No readable text was found."))
            paras = [re.sub(r"\s+", " ", p).strip() for s in doc.sections for p in s.text.split("\n")]
            counts = Counter(p for p in paras if len(p) >= 60)
            repeated = sum(1 for c in counts.values() if c >= 3)
            if repeated:
                out.append(check("Duplicate content", "info", f"{repeated} long line(s) repeat three or more times."))
        except Exception as exc:
            out.append(check("Readable content", "fail", getattr(exc, "args", ["The content could not be parsed."])[0]))

    states = [c["status"] for c in out]
    verdict = "problems" if "fail" in states else "warnings" if "warn" in states else "healthy"
    return {"verdict": verdict, "checks": out, "facts": facts, "note": NO_MALWARE_NOTE,
            "summary": {"ok": states.count("ok"), "info": states.count("info"), "warn": states.count("warn"), "fail": states.count("fail")}}
