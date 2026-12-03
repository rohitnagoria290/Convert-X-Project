"""Conversion Quality Report: deterministic original-vs-converted comparison.

The score is the weighted share of checks that passed. It is NOT an accuracy percentage, and nothing here is
produced by an AI model. 'ai_estimates' stays empty unless a human asks for model commentary separately.
"""

from __future__ import annotations

import difflib
import re
from collections import Counter

from app.ai.extract import ExtractedDoc

_NUM = re.compile(r"\d[\d,.]*\d|\d")
_WORD = re.compile(r"\w+", re.UNICODE)


def _norm_words(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text)]


def _recall(a: list[str], b: list[str]) -> float:
    if not a:
        return 1.0
    ca, cb = Counter(a), Counter(b)
    return sum(min(n, cb[w]) for w, n in ca.items()) / len(a)


def _numbers(text: str) -> Counter:
    return Counter(n.replace(",", "") for n in _NUM.findall(text))


def compare(orig: ExtractedDoc, conv: ExtractedDoc, orig_fonts: set[str] | None = None,
            conv_fonts: set[str] | None = None) -> dict:
    checks: list[dict] = []
    issues: list[dict] = []

    def add(name: str, status: str, detail: str, weight: float = 1.0, page: int | None = None) -> None:
        checks.append({"name": name, "status": status, "detail": detail, "weight": weight, "verified": True})
        if status in ("warn", "fail"):
            issues.append({"issue": name, "severity": status, "detail": detail, "page": page})

    ow, cw = _norm_words(orig.text), _norm_words(conv.text)
    if not ow and orig.scanned_pages:
        add("Original text", "info", "The original has no text layer (scanned), so text cannot be compared.", 0)
    elif not ow:
        add("Original text", "info", "The original contains no readable text.", 0)
    else:
        recall = _recall(ow, cw)
        status = "pass" if recall >= 0.98 else "warn" if recall >= 0.9 else "fail"
        add("Text completeness", status, f"{recall * 100:.1f}% of the original's words (counted with repeats) appear in the converted file.", 3)
        # order check on a bounded sample so large files stay fast
        sample = 6000
        seq = difflib.SequenceMatcher(None, ow[:sample], cw[:sample * 2], autojunk=False)
        ratio = sum(m.size for m in seq.get_matching_blocks()) / max(len(ow[:sample]), 1)
        add("Reading order", "pass" if ratio >= 0.95 else "warn",
            f"{ratio * 100:.1f}% of the first {min(len(ow), sample)} words appear in the same order.", 1)

        on, cn = _numbers(orig.text), _numbers(conv.text)
        lost = [n for n, c in on.items() if cn[n] < c]
        add("Numbers preserved", "pass" if not lost else "fail",
            "Every number from the original appears in the converted file." if not lost else
            f"{len(lost)} number(s) are missing or changed, for example: {', '.join(lost[:8])}.", 3)

        # lines that vanished entirely
        cset = " ".join(cw)
        missing = []
        for section in orig.sections:
            for line in section.text.split("\n"):
                lw = _norm_words(line)
                if len(lw) >= 5 and " ".join(lw) not in cset:
                    missing.append((section.page, line.strip()[:90]))
        if missing:
            add("Lines not found verbatim", "warn",
                f"{len(missing)} line(s) differ or are missing, e.g. “{missing[0][1]}”. (Line breaks and hyphenation can cause this.)", 1, missing[0][0])

    if orig.page_count and conv.page_count:
        same = orig.page_count == conv.page_count
        add("Page count", "pass" if same else "warn",
            f"Original {orig.page_count} page(s), converted {conv.page_count} page(s)." + ("" if same else " Layout or pagination changed."), 1)
        if ow and orig.ext == conv.ext == ".pdf":
            for o_sec in orig.sections:
                c_sec = next((s for s in conv.sections if s.page == o_sec.page), None)
                if c_sec is None:
                    add("Missing page", "fail", f"Page {o_sec.page} is missing from the converted file.", 2, o_sec.page)
                    continue
                r = _recall(_norm_words(o_sec.text), _norm_words(c_sec.text))
                if r < 0.9:
                    add("Page text differs", "warn", f"Page {o_sec.page}: only {r * 100:.0f}% of the words are present.", 1, o_sec.page)

    if orig.images or conv.images:
        status = "pass" if conv.images >= orig.images else "warn"
        add("Images", status, f"Original {orig.images} image(s), converted {conv.images} image(s)." +
            ("" if status == "pass" else " Some images were dropped."), 2)
    if orig.tables or conv.tables:
        status = "pass" if conv.tables >= orig.tables else "warn"
        add("Tables", status, f"Original {orig.tables} table(s), converted {conv.tables} table(s)." +
            ("" if status == "pass" else " Some tables may be broken into plain text."), 2)
    if orig.headings:
        text_l = conv.text.lower()
        lost = [h.text for h in orig.headings if h.text.lower() not in text_l][:6]
        add("Headings", "pass" if not lost else "warn",
            "All detected headings are present." if not lost else f"{len(lost)} heading(s) not found, e.g. “{lost[0]}”.", 1)
        if conv.headings or not lost:
            add("Heading structure", "pass" if len(conv.headings) >= max(1, len(orig.headings) // 2) else "warn",
                f"Original {len(orig.headings)} heading(s) detected; converted {len(conv.headings)} (styled headings).", 1)
    if orig_fonts is not None and conv_fonts is not None and orig_fonts:
        gone = sorted(f.split("+")[-1] for f in orig_fonts - conv_fonts)
        add("Fonts", "pass" if not gone else "warn",
            "Original fonts are all used in the converted file." if not gone else
            f"{len(gone)} original font(s) are not used in the converted file: {', '.join(gone[:6])}.", 1)

    weighted = [(c["weight"], c["status"]) for c in checks if c["weight"] > 0 and c["status"] in ("pass", "warn", "fail")]
    total = sum(w for w, _ in weighted)
    got = sum(w * {"pass": 1.0, "warn": 0.5, "fail": 0.0}[s] for w, s in weighted)
    passed = sum(1 for _, s in weighted if s == "pass")
    score = round(got / total * 100) if total else None
    return {
        "score": score,
        "score_basis": f"Weighted result of {len(weighted)} automatic checks ({passed} fully passed). "
                       "This is a checklist result, not a measured accuracy percentage.",
        "checks": checks, "issues": issues, "ai_estimates": None,
        "suggestions": _suggest(issues),
    }


def _suggest(issues: list[dict]) -> list[str]:
    names = {i["issue"] for i in issues}
    tips = []
    if "Numbers preserved" in names or "Text completeness" in names:
        tips.append("Compare the highlighted pages manually; if the source is a scan, run OCR first and convert the searchable PDF.")
    if "Tables" in names:
        tips.append("Use 'Extract tables' on the original PDF to get the tables as a spreadsheet instead.")
    if "Images" in names:
        tips.append("This tool path keeps text only; for images, convert the pages to images or use the original PDF.")
    if "Fonts" in names:
        tips.append("Install or embed the original fonts, or accept the substitution.")
    if "Page count" in names:
        tips.append("Pagination differs between formats; export to PDF from the original application if exact pages matter.")
    return tips
