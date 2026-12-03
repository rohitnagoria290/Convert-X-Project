"""Privacy Shield: detect personal data and REALLY remove it.

PDF redaction uses PyMuPDF redaction annotations that are applied (the text under the box is deleted from the
file, not hidden), and the result is re-read to verify that none of the removed values remain. Scanned pages
have no text layer, so personal data inside page images cannot be detected automatically.
"""

from __future__ import annotations

import hashlib
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from app.ai.extract import ExtractedDoc

CATEGORIES = ("email", "phone", "aadhaar", "pan", "credit_card", "ifsc", "ssn", "ip_address", "date_of_birth",
              "address", "passport")

_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?<![\w.])(?:\+\d{1,3}[\s\-]?)?(?:\(?\d{2,5}\)?[\s\-]?)?\d{3,5}[\s\-]?\d{4,5}(?![\w])")
_IN_MOBILE = re.compile(r"(?<!\d)(?:\+91[\s\-]?|0)?[6-9]\d{4}[\s\-]?\d{5}(?!\d)")
_AADHAAR = re.compile(r"(?<!\d)[2-9]\d{3}[\s\-]?\d{4}[\s\-]?\d{4}(?!\d)")
_PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_CARD = re.compile(r"(?<!\d)(?:\d[ \-]?){13,19}(?!\d)")
_IFSC = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")
_SSN = re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)")
_IP = re.compile(r"(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.])")
_DOB = re.compile(r"(?i)\b(?:d\.?o\.?b\.?|date of birth|born(?: on)?)\s*[:\-]?\s*(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4})")
_PASSPORT = re.compile(r"(?i)\bpassport(?:\s*(?:no|number|#))?\.?\s*[:\-]?\s*([A-Z]\d{7})\b")
_ADDRESS = re.compile(
    r"(?im)^.*\b(?:road|rd\.|street|st\.|nagar|marg|lane|colony|sector|apartment|flat|house no|h\.no|village|"
    r"mohalla|chowk|gali)\b.*\b\d{6}\b.*$")

_VERHOEFF_D = [[0,1,2,3,4,5,6,7,8,9],[1,2,3,4,0,6,7,8,9,5],[2,3,4,0,1,7,8,9,5,6],[3,4,0,1,2,8,9,5,6,7],
               [4,0,1,2,3,9,5,6,7,8],[5,9,8,7,6,0,4,3,2,1],[6,5,9,8,7,1,0,4,3,2],[7,6,5,9,8,2,1,0,4,3],
               [8,7,6,5,9,3,2,1,0,4],[9,8,7,6,5,4,3,2,1,0]]
_VERHOEFF_P = [[0,1,2,3,4,5,6,7,8,9],[1,5,7,6,2,8,3,0,9,4],[5,8,0,3,7,9,6,1,4,2],[8,9,1,6,0,4,3,5,2,7],
               [9,4,5,3,1,2,6,8,7,0],[4,2,8,6,5,7,3,9,0,1],[2,7,9,3,8,0,6,4,1,5],[7,0,4,6,9,1,3,2,5,8]]


def verhoeff_ok(number: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(number)):
        c = _VERHOEFF_D[c][_VERHOEFF_P[i % 8][int(ch)]]
    return c == 0


def luhn_ok(number: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(number)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
    return total % 10 == 0


@dataclass
class Finding:
    category: str
    value: str
    confidence: str  # "high" (format and checksum verified) | "medium" (format matches) | "low" (heuristic)
    where: str
    fid: str = ""
    count: int = 1

    def preview(self) -> str:
        v = re.sub(r"\s", "", self.value)
        if self.category == "email":
            user, _, domain = self.value.partition("@")
            return f"{user[:1]}***@{domain}"
        if len(v) <= 4:
            return "*" * len(v)
        return f"{'*' * (len(v) - 4)}{v[-4:]}"


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def detect_in_text(text: str, where: str) -> list[Finding]:
    found: list[Finding] = []

    def add(category: str, value: str, confidence: str) -> None:
        found.append(Finding(category, value.strip(), confidence, where))

    taken: list[tuple[int, int]] = []

    def free(span: tuple[int, int]) -> bool:
        return not any(span[0] < e and s < span[1] for s, e in taken)

    for m in _EMAIL.finditer(text):
        add("email", m.group(), "high"); taken.append(m.span())
    for m in _AADHAAR.finditer(text):
        digits = _digits(m.group())
        if len(digits) == 12 and verhoeff_ok(digits) and free(m.span()):
            add("aadhaar", m.group(), "high"); taken.append(m.span())
    for m in _CARD.finditer(text):
        digits = _digits(m.group())
        if 13 <= len(digits) <= 19 and luhn_ok(digits) and free(m.span()):
            add("credit_card", m.group(), "high"); taken.append(m.span())
    for rx, cat in ((_PAN, "pan"), (_IFSC, "ifsc"), (_SSN, "ssn")):
        for m in rx.finditer(text):
            if free(m.span()):
                add(cat, m.group(), "medium"); taken.append(m.span())
    for m in _IP.finditer(text):
        if free(m.span()):
            add("ip_address", m.group(), "medium"); taken.append(m.span())
    for m in _DOB.finditer(text):
        add("date_of_birth", m.group(1), "medium")
    for m in _PASSPORT.finditer(text):
        add("passport", m.group(1), "medium")
    for m in _IN_MOBILE.finditer(text):
        if free(m.span()):
            add("phone", m.group().strip(), "high" if m.group().strip().startswith("+91") else "medium")
            taken.append(m.span())
    for m in _PHONE.finditer(text):
        digits = _digits(m.group())
        if 9 <= len(digits) <= 13 and free(m.span()) and (m.group().strip().startswith("+") or "-" in m.group() or " " in m.group().strip()):
            add("phone", m.group().strip(), "low"); taken.append(m.span())
    for m in _ADDRESS.finditer(text):
        add("address", m.group().strip(), "low")
    return found


def scan(doc: ExtractedDoc) -> list[Finding]:
    """Aggregate findings per distinct value, keeping where they occur."""
    merged: dict[tuple[str, str], Finding] = {}
    for section in doc.sections:
        for f in detect_in_text(section.text, section.ref):
            key = (f.category, re.sub(r"\s+", " ", f.value))
            if key in merged:
                merged[key].count += 1
                if section.ref not in merged[key].where.split(", ")[:6]:
                    merged[key].where += f", {section.ref}"
            else:
                f.fid = hashlib.sha1(f"{key[0]}|{key[1]}".encode()).hexdigest()[:10]
                merged[key] = f
    return list(merged.values())


def has_sensitive(doc: ExtractedDoc) -> bool:
    """Used by the router: any HIGH/MEDIUM personal-data hit makes the document 'sensitive'."""
    return any(f.confidence in ("high", "medium") for f in scan(doc))


# -- redaction -----------------------------------------------------------------------------------
@dataclass
class RedactionReport:
    removed_values: int = 0
    located: int = 0
    not_located: list[str] = field(default_factory=list)
    verified_clean: bool = False
    leftovers: int = 0
    metadata_stripped: bool = False
    notes: list[str] = field(default_factory=list)


def _norm(value: str) -> str:
    return re.sub(r"\s+", "", value)


def _leftover_count(text: str, values: list[str]) -> int:
    squashed = _norm(text)
    return sum(1 for v in values if _norm(v) and _norm(v) in squashed)


def redact_pdf(src: Path, dest: Path, values: list[str], *, strip_metadata: bool, max_pages: int) -> RedactionReport:
    from app.services import pdf_service

    report = RedactionReport(removed_values=len(values), metadata_stripped=strip_metadata)
    doc = pdf_service.open_pymupdf(src, max_pages)
    try:
        located: set[str] = set()
        for page in doc:
            for value in values:
                hits = page.search_for(value)
                if not hits and "  " in value:
                    hits = page.search_for(re.sub(r"\s+", " ", value))
                for rect in hits:
                    page.add_redact_annot(rect, fill=(0, 0, 0))
                    located.add(value)
                    report.located += 1
            page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS, graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED)
        report.not_located = [v for v in values if v not in located]
        if strip_metadata:
            doc.set_metadata({})
            doc.del_xml_metadata()
            for page in doc:  # annotations and links can carry names and URLs
                for annot in list(page.annots() or []):
                    page.delete_annot(annot)
            try:
                for name in list(doc.embfile_names()):
                    doc.embfile_del(name)
            except Exception:
                pass
        doc.save(dest, garbage=4, clean=True, deflate=True)
    finally:
        doc.close()
    # Independent verification: re-open the OUTPUT file and look for every removed value.
    check = pymupdf.open(dest)
    try:
        text = "".join(page.get_text("text") for page in check)
        report.leftovers = _leftover_count(text, values)
    finally:
        check.close()
    report.verified_clean = report.leftovers == 0
    return report


def redact_text(text: str, values: list[str]) -> str:
    for value in sorted(values, key=len, reverse=True):
        text = re.sub(r"\s+".join(re.escape(p) for p in value.split()), "[REDACTED]", text) if value.split() else text
    return text


def redact_docx(src: Path, dest: Path, values: list[str], *, strip_metadata: bool) -> RedactionReport:
    import docx

    report = RedactionReport(removed_values=len(values), metadata_stripped=strip_metadata)
    document = docx.Document(str(src))

    def fix(paragraph) -> None:
        text = paragraph.text
        new = redact_text(text, values)
        if new != text and paragraph.runs:
            paragraph.runs[0].text = new
            for run in paragraph.runs[1:]:
                run.text = ""
            report.located += 1

    def walk_tables(tables) -> None:
        for table in tables:
            for row in table.rows:
                for cell in row.cells:
                    for p in cell.paragraphs:
                        fix(p)
                    walk_tables(cell.tables)

    for p in document.paragraphs:
        fix(p)
    walk_tables(document.tables)
    for section in document.sections:
        for part in (section.header, section.footer, section.first_page_header, section.first_page_footer):
            for p in part.paragraphs:
                fix(p)
            walk_tables(part.tables)
    if strip_metadata:
        props = document.core_properties
        for attr in ("author", "last_modified_by", "title", "subject", "keywords", "comments", "category"):
            setattr(props, attr, "")
    document.save(str(dest))
    # Verify against every XML part of the output (body, headers, footnotes, comments...).
    corpus = ""
    with zipfile.ZipFile(dest) as z:
        for info in z.infolist():
            if info.filename.endswith(".xml") and info.file_size < 50_000_000:
                raw = z.read(info.filename).decode("utf8", "ignore")
                corpus += re.sub(r"<[^>]+>", "", raw)
    report.leftovers = _leftover_count(corpus, values)
    report.verified_clean = report.leftovers == 0
    report.not_located = [] if report.verified_clean else [v for v in values if _norm(v) in _norm(corpus)]
    if report.leftovers:
        report.notes.append("Some values remain in parts of the file that this tool does not edit (such as text boxes).")
    return report
