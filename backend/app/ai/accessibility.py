"""Accessibility report (Phase 13). Reports measurable facts and suggestions. It never claims PDF/UA or WCAG compliance."""

from __future__ import annotations

from pathlib import Path

import pymupdf as fitz

from app.ai.extract import ExtractedDoc


def report(path: Path, doc: ExtractedDoc, *, max_pages: int = 300) -> dict:
    checks: list[dict] = []

    def add(name: str, status: str, detail: str) -> None:
        checks.append({"name": name, "status": status, "detail": detail})

    add("Headings", "pass" if doc.headings else "warn",
        f"{len(doc.headings)} heading(s) found." if doc.headings else
        "No headings were detected. Headings let screen-reader users jump around the document.")
    add("Text available", "pass" if doc.char_count and not doc.scanned_pages else "fail",
        "Text can be read by assistive technology." if doc.char_count and not doc.scanned_pages else
        f"{len(doc.scanned_pages)} page(s) are images without text. Run OCR so screen readers can read them.")
    suggestions: list[str] = []
    if doc.ext == ".pdf":
        with fitz.open(path) as pdf:
            if pdf.needs_pass:
                return {"checks": [], "suggestions": [], "summary": "Encrypted PDF cannot be checked.", "disclaimer": _D}
            meta = pdf.metadata or {}
            add("Document title", "pass" if (meta.get("title") or "").strip() else "warn",
                "A title is set." if (meta.get("title") or "").strip() else "No document title is set in the metadata.")
            lang = pdf.pdf_catalog() and pdf.xref_get_key(pdf.pdf_catalog(), "Lang")
            add("Language declared", "pass" if lang and lang[0] != "null" else "warn",
                "A document language is declared." if lang and lang[0] != "null" else "No document language is declared.")
            tagged = pdf.xref_get_key(pdf.pdf_catalog(), "MarkInfo")
            add("Tagged structure", "pass" if tagged and tagged[0] != "null" else "warn",
                "The PDF declares tagged structure." if tagged and tagged[0] != "null" else
                "No tagged-PDF marker. Screen readers may read in the wrong order. Re-export from the source application with tags.")
            no_alt = 0
            for page in list(pdf)[:max_pages]:
                no_alt += len(page.get_images())
            if no_alt:
                add("Images", "info", f"{no_alt} image(s) found. Alternative text cannot be verified from outside the tagged structure; "
                                      "add descriptions in the source document.")
                suggestions.append("Add alt text to meaningful images in the original document and export again.")
    elif doc.ext == ".docx":
        add("Tables", "info", f"{doc.tables} table(s). Make sure each has a header row.")
        add("Images", "info", f"{doc.images} image(s). Check that each has alt text in Word (Right-click → View Alt Text).")
    if not doc.headings:
        suggestions.append("Use real heading styles (Heading 1, Heading 2) rather than bold text.")
    if doc.scanned_pages:
        suggestions.append("Run OCR on scanned pages.")
    fails = sum(c["status"] == "fail" for c in checks)
    warns = sum(c["status"] == "warn" for c in checks)
    return {"checks": checks, "suggestions": suggestions,
            "summary": f"{fails} problem(s) and {warns} warning(s) found in the automatic checks.", "disclaimer": _D}


_D = ("These are automatic checks of a few common issues. They are not an accessibility audit and do not certify "
      "PDF/UA or WCAG compliance.")
