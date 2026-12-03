"""Phase 1: file understanding. Everything here is deterministic; an AI summary is optional and labelled."""

from __future__ import annotations

import re
from collections import Counter

from pydantic import BaseModel, Field

from app.ai import privacy
from app.ai.extract import ExtractedDoc

_STOP = set("""a an the and or of to in on for with is are was were be been it this that as by at from not but if then
so we you he she they i our your their his her its has have had will would can could should may might do does did
than such these those which who whom into over under more most also any all each other about between during before
after above below up down out off again further once here there when where why how both few some no nor only own same
too very just और का की के है हैं में से को पर यह वह एक ने भी कि तो हो था थे""".split())

_DATE_PATTERNS = [
    r"\b\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}\b",
    r"\b\d{4}-\d{2}-\d{2}\b",
    r"\b\d{1,2}(?:st|nd|rd|th)?\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?,?\s+\d{2,4}\b",
    r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}\b",
]
_MONEY = re.compile(r"(?:₹|Rs\.?|INR|\$|USD|€|EUR|£)\s?\d[\d,]*(?:\.\d+)?|\b\d[\d,]*(?:\.\d+)?\s?(?:rupees|dollars|lakh|crore)\b", re.I)
_PERCENT = re.compile(r"\b\d+(?:\.\d+)?\s?%")
_URL = re.compile(r"https?://[^\s)>\]]+")
_NAME = re.compile(r"\b(?:(?:Mr|Mrs|Ms|Dr|Prof|Shri|Smt)\.?\s+)?[A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,}){1,2}\b")

# keyword -> weight; the highest total wins, and a minimum score is required (otherwise "general document")
_KINDS = {
    "invoice or bill": ["invoice", "bill to", "gst", "total amount", "amount due", "tax", "qty", "unit price", "receipt"],
    "resume or CV": ["curriculum vitae", "resume", "experience", "education", "skills", "objective", "references"],
    "contract or agreement": ["agreement", "hereinafter", "party", "clause", "witness", "terms and conditions", "whereas"],
    "academic or research paper": ["abstract", "introduction", "methodology", "references", "conclusion", "keywords"],
    "project report or synopsis": ["synopsis", "project", "objective", "literature review", "implementation", "certificate"],
    "letter": ["dear", "sincerely", "regards", "yours faithfully", "subject:"],
    "financial statement": ["balance sheet", "profit and loss", "revenue", "assets", "liabilities", "statement of account"],
    "identity or application form": ["name of applicant", "date of birth", "signature", "form no", "declaration", "applicant"],
    "meeting notes or minutes": ["agenda", "minutes", "attendees", "action items", "meeting"],
}


class Entities(BaseModel):
    dates: list[str] = Field(default_factory=list)
    amounts: list[str] = Field(default_factory=list)
    percentages: list[str] = Field(default_factory=list)
    emails: list[str] = Field(default_factory=list)
    urls: list[str] = Field(default_factory=list)
    possible_names: list[str] = Field(default_factory=list)


class DocumentAnalysis(BaseModel):
    file_name: str
    file_type: str
    document_kind: str
    document_kind_basis: str
    language: str
    pages: int | None
    words: int
    reading_minutes: float
    headings: list[dict]
    tables: int
    images: int
    scanned_pages: list[int]
    metadata: dict[str, str]
    top_terms: list[str]
    entities: Entities
    sensitive_findings: dict[str, int]
    insights: list[str]
    warnings: list[str]
    ai_summary: str | None = None
    ai_route: dict | None = None
    notes: str = ("Facts above are computed by rules and can be verified in the file. "
                  "'Possible names' and the document kind are heuristics, not certainties.")


def detect_language(text: str) -> str:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return "unknown"
    counts = Counter()
    for c in letters:
        o = ord(c)
        if 0x0900 <= o <= 0x097F:
            counts["Devanagari (Hindi/Marathi/Sanskrit)"] += 1
        elif 0x0600 <= o <= 0x06FF:
            counts["Arabic script"] += 1
        elif 0x4E00 <= o <= 0x9FFF:
            counts["Chinese"] += 1
        elif 0x3040 <= o <= 0x30FF:
            counts["Japanese"] += 1
        elif 0xAC00 <= o <= 0xD7AF:
            counts["Korean"] += 1
        elif 0x0400 <= o <= 0x04FF:
            counts["Cyrillic"] += 1
        elif o < 0x250:
            counts["Latin script (English or similar)"] += 1
        else:
            counts["Other"] += 1
    top, n = counts.most_common(1)[0]
    share = n / len(letters)
    if share < 0.7 and len(counts) > 1:
        second = counts.most_common(2)[1][0]
        return f"Mixed: {top} and {second}"
    return top


def _uniq(items, limit: int) -> list[str]:
    seen, out = set(), []
    for item in items:
        key = item.strip()
        if key and key.lower() not in seen:
            seen.add(key.lower()); out.append(key)
        if len(out) >= limit:
            break
    return out


def classify(doc: ExtractedDoc) -> tuple[str, str]:
    text = doc.text[:60_000].lower()
    scores = {kind: sum(1 for kw in kws if kw in text) for kind, kws in _KINDS.items()}
    kind, score = max(scores.items(), key=lambda kv: kv[1])
    if doc.ext in (".csv", ".xlsx"):
        return "spreadsheet or tabular data", f"file type {doc.ext}"
    if doc.ext == ".json":
        return "structured data (JSON)", "file type .json"
    if score >= 3:
        hits = [kw for kw in _KINDS[kind] if kw in text][:4]
        return kind, "matched words: " + ", ".join(hits)
    return "general document", "no strong match with known document types"


def analyze(doc: ExtractedDoc) -> DocumentAnalysis:
    text = doc.text
    words = re.findall(r"\w+", text, re.UNICODE)
    kind, basis = classify(doc)
    dates: list[str] = []
    for rx in _DATE_PATTERNS:
        dates += re.findall(rx, text)
    entities = Entities(
        dates=_uniq(dates, 12),
        amounts=_uniq(_MONEY.findall(text), 12),
        percentages=_uniq(_PERCENT.findall(text), 8),
        emails=_uniq(re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", text), 8),
        urls=_uniq(_URL.findall(text), 8),
        possible_names=_uniq(_NAME.findall(text), 10),
    )
    freq = Counter(w.lower() for w in words if len(w) > 3 and w.lower() not in _STOP and not w.isdigit())
    findings = privacy.scan(doc)
    sensitive: dict[str, int] = {}
    for f in findings:
        sensitive[f.category] = sensitive.get(f.category, 0) + f.count

    insights: list[str] = []
    if doc.page_count:
        insights.append(f"{doc.page_count} page(s), about {len(words):,} words.")
    if doc.scanned_pages:
        insights.append(f"Pages {', '.join(map(str, doc.scanned_pages[:10]))} are scanned images with no selectable text.")
    if doc.tables:
        insights.append(f"{doc.tables} table(s) detected.")
    if doc.images:
        insights.append(f"{doc.images} embedded image(s).")
    if sensitive:
        insights.append("Possible personal data found: " + ", ".join(f"{k} ({v})" for k, v in sensitive.items())
                        + ". Such documents are processed locally by default.")
    if doc.metadata.get("author") or doc.metadata.get("last_modified_by"):
        insights.append("The file's metadata names an author. Consider cleaning it before sharing.")
    if not words:
        insights.append("No readable text was found.")
    return DocumentAnalysis(
        file_name=doc.name, file_type=doc.ext.lstrip(".").upper(), document_kind=kind, document_kind_basis=basis,
        language=detect_language(text), pages=doc.page_count, words=len(words),
        reading_minutes=round(len(words) / 220, 1),
        headings=[{"level": h.level, "text": h.text, "where": h.ref} for h in doc.headings[:40]],
        tables=doc.tables, images=doc.images, scanned_pages=doc.scanned_pages, metadata=doc.metadata,
        top_terms=[w for w, _ in freq.most_common(10)], entities=entities, sensitive_findings=sensitive,
        insights=insights, warnings=doc.warnings,
    )
