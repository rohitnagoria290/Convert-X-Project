"""Deterministic text and structure extraction. No AI is involved, so results are verifiable.

Every section carries a human-readable reference ("p.3", "Sheet1 rows 1-50") so answers can cite it.
"""

from __future__ import annotations

import csv
import io
import re
import statistics
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from app.core.exceptions import InvalidFile, UnsupportedFileType
from app.core.validation import check_zip_container
from app.services import pdf_service
from app.utils.text import decode_utf8

TEXT_EXTS = frozenset({".txt", ".md", ".csv", ".json"})
SUPPORTED = frozenset({".pdf", ".docx", ".xlsx"}) | TEXT_EXTS
CHUNK_CHARS = 3000


@dataclass
class Section:
    ref: str
    text: str
    page: int | None = None


@dataclass
class Heading:
    level: int
    text: str
    ref: str


@dataclass
class ExtractedDoc:
    name: str
    ext: str
    sections: list[Section] = field(default_factory=list)
    headings: list[Heading] = field(default_factory=list)
    metadata: dict[str, str] = field(default_factory=dict)
    page_count: int | None = None
    tables: int = 0
    images: int = 0
    scanned_pages: list[int] = field(default_factory=list)
    truncated: bool = False
    warnings: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n\n".join(s.text for s in self.sections)

    @property
    def char_count(self) -> int:
        return sum(len(s.text) for s in self.sections)


def _clip(doc: ExtractedDoc, limit: int) -> None:
    total = 0
    for i, section in enumerate(doc.sections):
        if total + len(section.text) > limit:
            section.text = section.text[: max(0, limit - total)]
            doc.sections = doc.sections[: i + 1]
            doc.truncated = True
            doc.warnings.append("The document is very large; only the first part was read.")
            return
        total += len(section.text)


def _split_text(text: str, label: str) -> list[Section]:
    parts, current, size = [], [], 0
    for para in re.split(r"\n\s*\n", text):
        if size + len(para) > CHUNK_CHARS and current:
            parts.append("\n\n".join(current)); current, size = [], 0
        while len(para) > CHUNK_CHARS:  # one huge paragraph
            parts.append(para[:CHUNK_CHARS]); para = para[CHUNK_CHARS:]
        current.append(para); size += len(para)
    if current:
        parts.append("\n\n".join(current))
    return [Section(ref=f"{label} part {i}" if len(parts) > 1 else label, text=p) for i, p in enumerate(parts, 1) if p.strip()]


# -- PDF ----------------------------------------------------------------------------------------
def _pdf(path: Path, name: str, max_pages: int, limit: int) -> ExtractedDoc:
    doc = ExtractedDoc(name=name, ext=".pdf")
    pdf = pdf_service.open_pymupdf(path, max_pages)
    try:
        doc.page_count = pdf.page_count
        doc.metadata = {k: str(v) for k, v in (pdf.metadata or {}).items() if v}
        sizes: list[float] = []
        pages_spans = []
        for page in pdf:
            try:
                blocks = page.get_text("dict")["blocks"]
            except Exception:
                blocks = []
            spans = [(s["size"], bool(s["flags"] & 16), "".join(c for c in s["text"]).strip())
                     for b in blocks if b.get("type") == 0 for line in b["lines"] for s in line["spans"] if s["text"].strip()]
            pages_spans.append(spans)
            sizes += [round(sz) for sz, _, t in spans for _ in range(min(len(t), 200))]
        body = statistics.median(sizes) if sizes else 11
        for number, page in enumerate(pdf, 1):
            text = page.get_text("text").strip()
            doc.sections.append(Section(ref=f"p.{number}", text=text, page=number))
            n_images = len(page.get_images(full=True))
            doc.images += n_images
            if len(text) < 20 and n_images:
                doc.scanned_pages.append(number)
            for size, bold, t in pages_spans[number - 1]:
                if 2 < len(t) <= 100 and (size >= body * 1.25 or (bold and size >= body * 1.05 and len(t) < 60)):
                    level = 1 if size >= body * 1.6 else 2 if size >= body * 1.3 else 3
                    doc.headings.append(Heading(level, t, f"p.{number}"))
            if len(text) > 40:
                try:
                    doc.tables += len(page.find_tables().tables)
                except Exception:
                    pass
    finally:
        pdf.close()
    if doc.scanned_pages:
        doc.warnings.append(f"{len(doc.scanned_pages)} page(s) have no text layer (scanned images). Use OCR to read them.")
    _clip(doc, limit)
    return doc


# -- DOCX ---------------------------------------------------------------------------------------
def _docx(path: Path, name: str, max_uncompressed: int, limit: int) -> ExtractedDoc:
    import docx

    check_zip_container(path, max_uncompressed, "Word document")
    try:
        document = docx.Document(str(path))
    except Exception:
        raise InvalidFile("This file could not be read as a Word document. It may be corrupted.") from None
    doc = ExtractedDoc(name=name, ext=".docx")
    props = document.core_properties
    for key in ("title", "author", "subject", "keywords", "last_modified_by", "comments"):
        value = getattr(props, key, "")
        if value:
            doc.metadata[key] = str(value)
    if props.created:
        doc.metadata["created"] = props.created.isoformat()
    doc.tables = len(document.tables)
    doc.images = len(document.inline_shapes)

    current_ref, buffer = "Start", []

    def flush() -> None:
        if buffer:
            doc.sections.extend(_split_text("\n".join(buffer), current_ref))
            buffer.clear()

    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        style = (paragraph.style.name if paragraph.style is not None else "") or ""
        match = re.match(r"(?:Heading|Title)\s*(\d?)", style)
        if match and text:
            flush()
            current_ref = text[:60]
            doc.headings.append(Heading(int(match.group(1) or 1), text, current_ref))
        if text:
            buffer.append(text)
    flush()
    for index, table in enumerate(document.tables, 1):
        rows = [" | ".join(cell.text.strip() for cell in row.cells) for row in table.rows[:200]]
        doc.sections.append(Section(ref=f"table {index}", text="\n".join(rows)))
    _clip(doc, limit)
    return doc


# -- spreadsheets and text -----------------------------------------------------------------------
def _xlsx(path: Path, name: str, max_uncompressed: int, limit: int) -> ExtractedDoc:
    import openpyxl

    check_zip_container(path, max_uncompressed, "spreadsheet")
    doc = ExtractedDoc(name=name, ext=".xlsx")
    try:
        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception:
        raise InvalidFile("This file could not be read as an Excel workbook. It may be corrupted.") from None
    try:
        for sheet in book.worksheets:
            rows, start = [], 1
            for number, row in enumerate(sheet.iter_rows(values_only=True), 1):
                rows.append(" | ".join("" if v is None else str(v) for v in row))
                if len(rows) == 50:
                    doc.sections.append(Section(ref=f"{sheet.title} rows {start}-{number}", text="\n".join(rows)))
                    rows, start = [], number + 1
                if sum(len(s.text) for s in doc.sections) > limit:
                    break
            if rows:
                doc.sections.append(Section(ref=f"{sheet.title} rows {start}-{start + len(rows) - 1}", text="\n".join(rows)))
            doc.headings.append(Heading(1, f"Sheet: {sheet.title}", sheet.title))
    finally:
        book.close()
    _clip(doc, limit)
    return doc


def _csv(data: str, name: str, limit: int) -> ExtractedDoc:
    doc = ExtractedDoc(name=name, ext=".csv")
    try:
        dialect = csv.Sniffer().sniff(data[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(data), dialect))
    if rows:
        doc.metadata["columns"] = ", ".join(rows[0][:30])
        doc.metadata["rows"] = str(len(rows) - 1)
    header = " | ".join(rows[0]) if rows else ""
    for start in range(1, max(len(rows), 2), 50):
        chunk = rows[start:start + 50]
        if chunk:
            text = header + "\n" + "\n".join(" | ".join(r) for r in chunk)
            doc.sections.append(Section(ref=f"rows {start}-{start + len(chunk) - 1}", text=text))
    if not doc.sections and rows:
        doc.sections.append(Section(ref="header", text=header))
    _clip(doc, limit)
    return doc


def _plain(data: str, name: str, ext: str, limit: int) -> ExtractedDoc:
    doc = ExtractedDoc(name=name, ext=ext)
    for m in re.finditer(r"^(#{1,6})\s+(.+)$", data, re.M):
        doc.headings.append(Heading(len(m.group(1)), m.group(2).strip(), f"line {data[:m.start()].count(chr(10)) + 1}"))
    doc.sections = _split_text(data, "text")
    _clip(doc, limit)
    return doc


def extract(path: Path, ext: str, name: str, *, max_pages: int = 300, max_uncompressed: int = 200 * 1024 * 1024,
            max_chars: int = 2_000_000) -> ExtractedDoc:
    if ext == ".pdf":
        return _pdf(path, name, max_pages, max_chars)
    if ext == ".docx":
        return _docx(path, name, max_uncompressed, max_chars)
    if ext == ".xlsx":
        return _xlsx(path, name, max_uncompressed, max_chars)
    if ext in TEXT_EXTS:
        data = decode_utf8(path.read_bytes(), "text file")
        return _csv(data, name, max_chars) if ext == ".csv" else _plain(data, name, ext, max_chars)
    raise UnsupportedFileType(f"Files of type {ext or 'unknown'} are not supported for this feature.")
