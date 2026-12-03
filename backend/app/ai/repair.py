"""File Repair Assistant. Never touches the original: recovered content is always written to a NEW file."""

from __future__ import annotations

import re
import struct
import zipfile
import zlib
from pathlib import Path

import pymupdf

from app.core.exceptions import InvalidFile
from app.services.conversion_service import ConversionContext, ConversionOutput
from app.utils.file_helpers import human_size, safe_filename

_XML_TEXT = re.compile(r"<w:t[^>]*>([^<]*)</w:t>|(</w:p>)")


def _salvage_zip_members(data: bytes, limit: int) -> dict[str, bytes]:
    """Read local file headers directly, so members survive even when the central directory is destroyed."""
    out: dict[str, bytes] = {}
    pos, total = 0, 0
    while True:
        pos = data.find(b"PK\x03\x04", pos)
        if pos < 0 or pos + 30 > len(data):
            break
        try:
            _, _, flags, method, _, _, crc, csize, usize, nlen, elen = struct.unpack("<4sHHHHHIIIHH", data[pos:pos + 30])
            name = data[pos + 30:pos + 30 + nlen].decode("utf8", "ignore")
        except struct.error:
            pos += 4
            continue
        start = pos + 30 + nlen + elen
        pos += 4
        if not name or name.endswith("/") or ".." in name or name.startswith("/") or flags & 1:
            continue
        try:
            if method == 0 and csize:
                blob = data[start:start + csize]
            elif method == 8:
                d = zlib.decompressobj(-15)
                blob = d.decompress(data[start:], limit - total + 1)
            else:
                continue
        except zlib.error:
            continue
        total += len(blob)
        if total > limit:
            raise InvalidFile("The archive expands beyond the safe size limit and was not processed.")
        if len(out) > 5000:
            break
        out[name] = blob
    return out


def _docx_text(members: dict[str, bytes]) -> str:
    xml = members.get("word/document.xml", b"").decode("utf8", "ignore")
    pieces = [m.group(1) if m.group(1) is not None else "\n" for m in _XML_TEXT.finditer(xml)]
    return re.sub(r"&amp;", "&", re.sub(r"&lt;", "<", re.sub(r"&gt;", ">", "".join(pieces)))).strip()


def diagnose(path: Path, ext: str) -> dict:
    head = path.read_bytes()[:1024]
    tail = path.read_bytes()[-2048:] if path.stat().st_size > 2048 else path.read_bytes()
    info: dict = {"size": human_size(path.stat().st_size), "extension": ext}
    if ext == ".pdf":
        info["has_pdf_header"] = head.lstrip().startswith(b"%PDF")
        info["has_eof_marker"] = b"%%EOF" in tail
    elif ext in (".docx", ".xlsx", ".zip"):
        info["has_zip_header"] = head.startswith(b"PK")
        try:
            with zipfile.ZipFile(path) as z:
                info["zip_ok"] = z.testzip() is None
                info["bad_member"] = z.testzip()
        except zipfile.BadZipFile:
            info["zip_ok"] = False
    return info


def repair(ctx: ConversionContext) -> ConversionOutput:
    src = ctx.source
    diagnosis = diagnose(src.path, src.ext)
    notes: list[str] = []
    if src.ext == ".pdf":
        return _repair_pdf(ctx, diagnosis, notes)
    if src.ext in (".docx", ".xlsx"):
        return _repair_zip(ctx, diagnosis, notes)
    raise InvalidFile("Repair supports PDF, DOCX and XLSX files.")


def _repair_pdf(ctx: ConversionContext, diagnosis: dict, notes: list[str]) -> ConversionOutput:
    src = ctx.source
    data = src.path.read_bytes()
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")  # MuPDF rebuilds a broken cross-reference table itself
    except Exception:
        doc = None
    if doc is not None and doc.page_count > 0 and not (doc.needs_pass or doc.is_encrypted):
        repaired = bool(getattr(doc, "is_repaired", False))
        good, bad = [], []
        for i in range(doc.page_count):
            try:
                doc[i].get_text("text")
                doc[i].get_pixmap(dpi=20)
                good.append(i)
            except Exception:
                bad.append(i + 1)
        out = ctx.new_output_path(".pdf")
        try:
            if bad:
                doc.select(good)
            doc.save(out, garbage=4, clean=True, deflate=True)
        finally:
            doc.close()
        notes.append("The file structure was damaged and has been rebuilt." if repaired else
                     "The file opened normally; it was re-saved with a clean structure.")
        if bad:
            notes.append(f"Page(s) {', '.join(map(str, bad))} could not be recovered and were left out (partial recovery).")
        status = "partial" if bad else ("repaired" if repaired else "no_damage_found")
        return ConversionOutput(out, safe_filename(src.original_name, ".pdf", "-recovered"), "application/pdf", notes,
                                {"status": status, "pages_recovered": len(good), "pages_lost": len(bad),
                                 "diagnosis": ", ".join(f"{k}={v}" for k, v in diagnosis.items())})
    # Last resort: pull whatever text objects pypdf can still read.
    from pypdf import PdfReader

    texts: list[str] = []
    try:
        reader = PdfReader(src.path, strict=False)
        for number, page in enumerate(reader.pages, 1):
            try:
                t = (page.extract_text() or "").strip()
            except Exception:
                t = ""
            if t:
                texts.append(f"--- Page {number} ---\n{t}")
    except Exception:
        pass
    if not texts:
        raise InvalidFile("Nothing could be recovered from this PDF. It may be too badly damaged, empty, or password-protected.")
    out = ctx.new_output_path(".txt")
    out.write_text("\n\n".join(texts), "utf8")
    notes.append("The PDF structure could not be rebuilt. Only readable text was recovered, as a text file (partial recovery).")
    return ConversionOutput(out, safe_filename(src.original_name, ".txt", "-recovered-text"), "text/plain; charset=utf-8", notes,
                            {"status": "text_only", "pages_recovered": len(texts)})


def _repair_zip(ctx: ConversionContext, diagnosis: dict, notes: list[str]) -> ConversionOutput:
    src = ctx.source
    limit = ctx.settings.max_decompressed_bytes
    members = _salvage_zip_members(src.path.read_bytes(), limit)
    if not members:
        raise InvalidFile("Nothing could be recovered from this file. It may be too badly damaged.")
    required = "word/document.xml" if src.ext == ".docx" else "xl/workbook.xml"
    mime = ("application/vnd.openxmlformats-officedocument.wordprocessingml.document" if src.ext == ".docx"
            else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    if required in members and "[Content_Types].xml" in members:
        out = ctx.new_output_path(src.ext)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for name, blob in members.items():
                z.writestr(name, blob)
        try:  # prove it opens
            if src.ext == ".docx":
                import docx
                docx.Document(str(out))
            else:
                import openpyxl
                openpyxl.load_workbook(out, read_only=True).close()
            notes.append(f"Recovered {len(members)} parts of the file and re-packaged them. Open the result and check it.")
            return ConversionOutput(out, safe_filename(src.original_name, src.ext, "-recovered"), mime, notes,
                                    {"status": "repaired", "parts_recovered": len(members)})
        except Exception:
            out.unlink(missing_ok=True)
    if src.ext == ".docx":
        text = _docx_text(members)
        if text:
            out = ctx.new_output_path(".txt")
            out.write_text(text, "utf8")
            notes.append("The document could not be rebuilt as a Word file, but its text was recovered (partial recovery). "
                         "Formatting, images and tables are lost.")
            return ConversionOutput(out, safe_filename(src.original_name, ".txt", "-recovered-text"), "text/plain; charset=utf-8",
                                    notes, {"status": "text_only", "parts_recovered": len(members)})
    raise InvalidFile("Some parts were readable, but not enough to rebuild a usable file.")
