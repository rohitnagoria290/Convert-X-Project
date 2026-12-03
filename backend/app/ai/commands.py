"""Natural-language commands -> validated, allowlisted action plans (Phases 3 and 4).

Two interchangeable parsers feed the same validator:
  * a deterministic rule parser (works with no AI at all), and
  * an optional LLM parser that must answer in JSON and can only name registered actions.
The model never sees document content here (only the file name, type and size), and nothing it returns is
executed unless it passes pydantic validation against the registry in actions.py.
"""

from __future__ import annotations

import json
import re

from pydantic import BaseModel, Field, ValidationError

from app.ai import actions as act
from app.ai import prompts
from app.ai.provider_router import ProviderRouter
from app.ai.schemas import AIOptions, Task
from app.ai.translate import LANGUAGES

MAX_PROMPT_CHARS = 600
_LANG_ALIASES = {"हिंदी": "hindi", "हिन्दी": "hindi", "english": "english", "angrezi": "english"}


class FileFacts(BaseModel):
    name: str
    ext: str
    size: int = 0
    pages: int | None = None
    scanned_pages: int = 0
    has_text: bool = True


class StepPlan(BaseModel):
    action: str
    label: str
    params: dict = Field(default_factory=dict)
    description: str = ""
    heavy: bool = False
    needs_ai: bool = False
    lossy: bool = False
    output_ext: str = ""
    available: bool = True
    unavailable_reason: str = ""
    auto_added: bool = False
    why: str = ""


class Plan(BaseModel):
    steps: list[StepPlan] = Field(default_factory=list)
    explanation: str = ""
    issues: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    alternatives: list[str] = Field(default_factory=list)
    source: str = "rules"
    valid: bool = False
    requires_ai: bool = False
    needs_confirmation: bool = False
    estimate: str = ""
    final_ext: str = ""


# -- rule parser ------------------------------------------------------------------------------------
_FORMAT_WORDS = r"(word|docx|pdf|text|txt|csv|excel|xlsx|json|png|jpe?g|jpg|webp|images?)"
_TARGET = re.compile(rf"\b(?:to|into|as|in)\s+(?:an?\s+|the\s+)?(?:[a-z]+\s+)?{_FORMAT_WORDS}\b")
_LANG_ALT = "|".join(sorted(list(LANGUAGES) + list(_LANG_ALIASES), key=len, reverse=True))


def _lang_key(word: str) -> str:
    return _LANG_ALIASES.get(word, word)


def _pages_from(text: str) -> str | None:
    m = re.search(r"\bpages?\s+((?:\d+\s*(?:,|and|&|to|-|–)?\s*)+)", text)
    if not m:
        return None
    s = m.group(1).strip().rstrip(",&-")
    s = re.sub(r"\s*(?:and|&)\s*", ",", s)
    s = re.sub(r"\s+to\s+", "-", s)
    s = re.sub(r"\s+", ",", s.strip())
    s = re.sub(r",{2,}", ",", s).strip(",")
    return s or None


def _size_kb(text: str) -> int | None:
    m = re.search(r"(?:to|under|below|around|about|approximately|approx\.?|near|within|less than|max(?:imum)?)\s*~?\s*"
                  r"(\d+(?:\.\d+)?)\s*(kb|mb|k|m)\b", text)
    if not m:
        return None
    value = float(m.group(1)) * (1024 if m.group(2).startswith("m") else 1)
    return int(round(value))


_REDACT_WORDS = {"email": "email", "e-mail": "email", "phone": "phone", "mobile": "phone", "aadhaar": "aadhaar",
                 "aadhar": "aadhaar", "pan": "pan", "card": "credit_card", "ifsc": "ifsc", "ssn": "ssn",
                 "passport": "passport", "address": "address", "dob": "date_of_birth", "birth": "date_of_birth"}
_REDACT_DEFAULT = ["email", "phone", "aadhaar", "pan", "credit_card", "ifsc", "ssn", "passport", "date_of_birth"]


def parse_rules(prompt: str, ext: str) -> list[tuple[int, str, dict]]:
    t = prompt.lower()
    found: list[tuple[int, str, dict]] = []

    def add(pos: int, action: str, params: dict | None = None) -> None:
        found.append((pos, action, params or {}))

    # translation
    tm = (re.search(rf"(?:translat\w*|into|to|in)\s+(?:the\s+)?({_LANG_ALT})\b", t)
          or re.search(rf"\b({_LANG_ALT})\s+(?:word|docx|document|pdf|text|version|translation)\b", t))
    lang = _lang_key(tm.group(1)) if tm else None
    if lang and (lang != "english" or re.search(r"translat", t)):
        add(tm.start(), "translate", {"target_language": lang})
    # blank pages, metadata, repair, redaction, tables
    if m := re.search(r"\b(?:remove|delete|drop|skip|without)\s+(?:all\s+)?(?:the\s+)?(?:blank|empty)\s+pages?", t):
        add(m.start(), "remove_blank_pages")
    if m := re.search(r"\b(?:remove|strip|clean|delete|wipe)\s+(?:the\s+|all\s+)?(?:metadata|exif|author)", t):
        add(m.start(), "strip_metadata")
    if m := re.search(r"\b(?:repair|fix|recover|restore|salvage)\b", t):
        add(m.start(), "repair")
    if m := re.search(r"\b(?:redact|anonymi[sz]e|mask|hide|remove|blur)\b[^.]*?\b(?:personal|sensitive|private|email|e-mail|phone|mobile|aadhaar|aadhar|pan|credit card|card|ssn|passport|ifsc|address)\w*", t) or \
            re.search(r"\bredact", t):
        cats = sorted({v for k, v in _REDACT_WORDS.items() if re.search(rf"\b{re.escape(k)}\w*", t)}) or _REDACT_DEFAULT
        add(m.start(), "redact", {"categories": cats})
    if m := re.search(r"\b(?:extract|get|export)\s+(?:all\s+)?(?:the\s+)?tables?", t):
        add(m.start(), "extract_tables")
    # compression
    if m := re.search(r"\b(?:compress|reduce|shrink|optimi[sz]e|make\s+(?:it\s+)?smaller|lower the size)", t):
        kb = _size_kb(t)
        add(m.start(), "compress_pdf" if ext == ".pdf" else "image_convert",
            ({"target_kb": kb} if kb else {"level": "strong" if re.search(r"strong|maximum|as small", t) else "balanced"})
            if ext == ".pdf" else {"target_format": "jpg", "quality": 60})
    # page extraction
    if m := re.search(r"\b(?:extract|keep|only|select|get|take|split out)\b[^.]*?\bpages?\s+\d", t):
        pages = _pages_from(t[m.start():])
        if pages:
            add(m.start(), "extract_pages", {"pages": pages})
    # OCR
    if m := re.search(r"\b(?:ocr|searchable|scanned|scan(?:s)?\b|recogni[sz]e text)", t):
        output = "text" if re.search(r"\b(?:to|as|into)\s+(?:plain\s+)?(?:text|txt)\b|extract text|text from", t) and "searchable" not in t else "searchable_pdf"
        language = "hin+eng" if re.search(r"hindi|हिंदी|devanagari", t) and not tm else "eng"
        add(m.start(), "ocr", {"output": output, "language": language})
    # format targets, resolved by the input type
    for m in _TARGET.finditer(t):
        target = m.group(1)
        key = (ext, target)
        if ext == ".pdf" and target in ("word", "docx"):
            add(m.start(), "pdf_to_word")
        elif ext == ".pdf" and target in ("text", "txt"):
            if not any(a == "ocr" for _, a, _ in found):
                add(m.start(), "pdf_to_text")
        elif ext == ".pdf" and target in ("image", "images", "png", "jpg", "jpeg"):
            add(m.start(), "pdf_to_images", {"format": "png" if target in ("png",) else "jpg" if target in ("jpg", "jpeg") else "png"})
        elif ext == ".docx" and target == "pdf":
            add(m.start(), "docx_to_pdf")
        elif ext in (".txt", ".md") and target == "pdf":
            add(m.start(), "txt_to_pdf")
        elif ext in act.IMG and target == "pdf":
            add(m.start(), "images_to_pdf")
        elif ext in act.IMG and target in ("png", "jpg", "jpeg", "webp"):
            add(m.start(), "image_convert", {"target_format": "jpg" if target == "jpeg" else target})
        elif ext == ".csv" and target in ("excel", "xlsx"):
            add(m.start(), "csv_to_xlsx", {"keep_text": True})
        elif ext == ".xlsx" and target == "csv":
            add(m.start(), "xlsx_to_csv")
        elif ext == ".json" and target == "csv":
            add(m.start(), "json_to_csv")
        elif ext == ".csv" and target == "json":
            add(m.start(), "csv_to_json")
        elif ext == ".docx" and target in ("text", "txt"):
            pass
    if ext == ".json" and (m := re.search(r"\b(?:format|pretty|prettify|beautify|minify|validate)\b", t)):
        add(m.start(), "json_format", {"mode": "minify" if "minify" in t else "pretty"})
    if "pdf" in t and ext == ".pdf" and re.search(r"\bextract\s+(?:the\s+)?text\b", t) and not any(a in ("ocr", "pdf_to_text") for _, a, _ in found):
        add(t.index("extract"), "pdf_to_text")
    # final "... hindi pdf" request after translation
    if lang and re.search(rf"\b{lang}\s+pdf\b|\bpdf\s+in\s+{lang}\b|translated pdf", t) and ext != ".pdf":
        add(len(t), "docx_to_pdf")

    found.sort(key=lambda x: x[0])
    deduped: list[tuple[int, str, dict]] = []
    for item in found:
        if not any(i[1] == item[1] for i in deduped):
            deduped.append(item)
    return deduped


# -- resolution and validation ------------------------------------------------------------------------
def _step(action: str, params: dict, in_ext: str, *, auto: bool = False, why: str = "") -> tuple[StepPlan, str]:
    spec = act.REGISTRY[action]
    model = spec.params(**params)
    out_ext = spec.produces(model, in_ext)
    return StepPlan(action=action, label=spec.label, params=model.model_dump(), description=spec.description,
                    heavy=spec.heavy, needs_ai=spec.needs_ai, lossy=spec.lossy, output_ext=out_ext, auto_added=auto,
                    why=why), out_ext


def resolve(raw: list[tuple[str, dict]], facts: FileFacts, caps: dict, ai_available: bool, source: str,
            explanation: str = "") -> Plan:
    plan = Plan(source=source, explanation=explanation)
    avail = act.availability(caps, ai_available)
    ext = facts.ext
    scanned = facts.pages and facts.scanned_pages and facts.scanned_pages >= max(1, facts.pages // 2)
    steps: list[StepPlan] = []

    def push(action: str, params: dict, **kw) -> None:
        nonlocal ext
        step, ext = _step(action, params, ext, **kw)
        ok, reason = avail.get(action, (False, "unknown action"))
        step.available, step.unavailable_reason = ok, reason
        steps.append(step)

    for action, params in raw:
        spec = act.REGISTRY.get(action)
        if spec is None:
            plan.issues.append(f"'{action}' is not an available operation and was ignored.")
            continue
        try:
            spec.params(**params)
        except ValidationError as exc:
            plan.issues.append(f"{spec.label}: " + "; ".join(e["msg"] for e in exc.errors()[:2]))
            continue
        if action == "pdf_to_word" and ext == ".docx":
            continue  # already produced by an earlier (auto-inserted) step
        # a scanned PDF has no text for these steps: add OCR first
        if ext == ".pdf" and scanned and action in ("pdf_to_word", "pdf_to_text", "extract_tables", "translate"):
            if not any(s.action == "ocr" for s in steps):
                push("ocr", {"output": "searchable_pdf", "language": "eng"}, auto=True,
                     why="This PDF is scanned (no text layer), so OCR is needed before its text can be used.")
        if ext not in spec.inputs:
            if action == "translate" and ext == ".pdf":
                push("pdf_to_word", {}, auto=True, why="Translation works on Word or text files, so the PDF is converted first.")
            elif action == "translate" and ext in act.IMG:
                push("ocr", {"output": "text", "language": "eng"}, auto=True, why="OCR turns the image into text first.")
            else:
                need = ", ".join(sorted(spec.inputs))
                plan.issues.append(f"{spec.label} needs a {need} file, but at this point the file is {ext or 'unknown'}.")
                plan.alternatives.append(f"Do {spec.label.lower()} on a {need} file instead.")
                continue
        push(action, params)

    plan.steps = steps
    plan.final_ext = ext
    plan.requires_ai = any(s.needs_ai for s in steps)
    plan.needs_confirmation = any(s.needs_ai or s.lossy or s.heavy or s.action in ("redact",) for s in steps) or len(steps) > 1
    for s in steps:
        if not s.available:
            plan.issues.append(f"{s.label} is not available: {s.unavailable_reason}")
    if any(s.lossy for s in steps):
        plan.warnings.append("Compression is lossy for images; text and vector content stay sharp.")
    if any(s.action == "pdf_to_word" for s in steps):
        plan.warnings.append("PDF → Word keeps text only; tables, images and exact layout are not preserved.")
    if any(s.action == "ocr" for s in steps):
        plan.warnings.append("OCR cannot read handwriting reliably; low-confidence pages are flagged in the result.")
    if any(s.action == "translate" for s in steps):
        plan.warnings.append("Machine translation needs a human check. Names and terminology cannot be fully verified.")
    pages = facts.pages or 1
    secs = sum((3 * pages if s.action == "ocr" else 4 * pages if s.action == "translate" else 1) for s in steps)
    if steps:
        plan.estimate = (f"Rough estimate: about {max(2, secs)} seconds. This depends on your computer and any AI model used."
                         if any(s.heavy for s in steps) else "Usually a few seconds.")
    plan.valid = bool(steps) and not plan.issues
    if not steps and not plan.issues:
        plan.issues.append("I could not work out what to do with this file.")
    if not plan.explanation:
        plan.explanation = " → ".join(s.label for s in steps) if steps else ""
    return plan


def examples_for(ext: str) -> list[str]:
    base = {
        ".pdf": ["Convert this PDF to Word", "Compress this PDF to about 500 KB", "Extract pages 2, 4 and 7",
                 "Remove blank pages and compress", "Translate to Hindi and convert to Word", "Redact emails and phone numbers"],
        ".docx": ["Convert this to PDF", "Translate this into Hindi", "Remove metadata"],
        ".xlsx": ["Convert this Excel file to CSV"], ".csv": ["Convert this CSV to Excel and keep leading zeros", "Convert this CSV to JSON"],
        ".json": ["Format this JSON", "Convert this JSON to CSV"], ".txt": ["Convert this text to PDF", "Translate to Hindi"],
    }
    return base.get(ext, ["Convert this image to PNG", "Convert this image to PDF", "Extract text from this image"])


async def build_plan(prompt: str, facts: FileFacts, *, caps: dict, router: ProviderRouter | None, ai_options: AIOptions,
                     use_ai: bool = False) -> Plan:
    prompt = (prompt or "").strip()
    if not prompt:
        return Plan(issues=["Please describe what you want to do."], alternatives=examples_for(facts.ext))
    if len(prompt) > MAX_PROMPT_CHARS:
        return Plan(issues=[f"Please keep the request under {MAX_PROMPT_CHARS} characters."])
    ai_available = False
    if router is not None:
        try:
            await router.choose(Task.PLAN, ai_options, sensitive=False)
            ai_available = True
        except Exception:
            ai_available = False
    raw = [(a, p) for _, a, p in parse_rules(prompt, facts.ext)]
    if raw and not use_ai:
        plan = resolve(raw, facts, caps, ai_available, "rules")
        if plan.valid or plan.issues:
            return plan
    if (use_ai or not raw) and router is not None:
        try:
            messages = prompts.plan_messages(prompt, act.schema_for_llm(), f"{facts.name} ({facts.ext}, {facts.pages or '?'} pages)")
            result, info = await router.chat(Task.PLAN, messages, ai_options, sensitive=False, json_mode=True, max_tokens=500)
            data = json.loads(re.sub(r"^```(?:json)?|```$", "", result.text.strip(), flags=re.M).strip())
            steps = data.get("steps", []) if isinstance(data, dict) else []
            if not isinstance(steps, list) or len(steps) > 8:
                raise ValueError("bad steps")
            llm_raw = [(str(s.get("action", "")), s.get("params") or {}) for s in steps if isinstance(s, dict)]
            plan = resolve(llm_raw, facts, caps, True, "ai", str(data.get("explanation", ""))[:400])
            plan.warnings.append(f"This plan was suggested by {info.model} ({info.kind}) and validated against the allowed operations.")
            if plan.steps or plan.issues:
                return plan
        except Exception:
            pass
    if raw:
        return resolve(raw, facts, caps, ai_available, "rules")
    return Plan(issues=["I could not turn that into an operation I can run. Try one of the examples."],
                alternatives=examples_for(facts.ext))
