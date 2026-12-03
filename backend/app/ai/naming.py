"""Smart file naming and tagging. Suggestions only: the user reviews and chooses before anything is applied."""

from __future__ import annotations

import re
from datetime import date

from app.ai.analysis import DocumentAnalysis
from app.ai.extract import ExtractedDoc
from app.utils.file_helpers import safe_stem

_KIND_SLUG = {"invoice or bill": "invoice", "resume or CV": "resume", "contract or agreement": "agreement",
              "academic or research paper": "paper", "project report or synopsis": "project-report", "letter": "letter",
              "financial statement": "financial-statement", "identity or application form": "form",
              "meeting notes or minutes": "meeting-notes", "spreadsheet or tabular data": "data",
              "structured data (JSON)": "data", "general document": "document"}


def _slug(text: str, limit: int = 60) -> str:
    text = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE).strip()
    text = re.sub(r"[\s_]+", "-", text).strip("-")
    return text[:limit].rstrip("-")


def _first_date(analysis: DocumentAnalysis) -> str:
    for d in analysis.entities.dates:
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})$", d)
        if m:
            return d
        m = re.match(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})$", d)
        if m and 1 <= int(m.group(2)) <= 12 and 1 <= int(m.group(1)) <= 31:
            return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    return ""


def suggest(doc: ExtractedDoc, analysis: DocumentAnalysis) -> dict:
    title = doc.metadata.get("title", "").strip()
    if not title and doc.headings:
        title = doc.headings[0].text
    if not title:
        first = next((l.strip() for s in doc.sections for l in s.text.split("\n") if 8 <= len(l.strip()) <= 90), "")
        title = first
    kind = _KIND_SLUG.get(analysis.document_kind, "document")
    when = _first_date(analysis)
    names: list[str] = []
    if title:
        names.append(_slug(title))
    if title and when:
        names.append(_slug(f"{kind} {when} {title}", 70))
    top = "-".join(analysis.top_terms[:3])
    names.append(_slug(f"{kind} {top} {when}".strip(), 70))
    seen, final = set(), []
    for n in names:
        n = safe_stem(n) if n else ""
        if n and n.lower() not in seen:
            seen.add(n.lower()); final.append(n)
    tags = [kind] + [t for t in analysis.top_terms[:4]]
    if analysis.language != "unknown":
        tags.append(analysis.language.split(" (")[0].lower())
    return {"names": final[:3] or [safe_stem(doc.name)], "tags": list(dict.fromkeys(tags))[:6],
            "category": analysis.document_kind, "date_found": when or None,
            "note": "These are suggestions. Pick one or type your own; nothing is renamed until you confirm.",
            "source": "rules"}
