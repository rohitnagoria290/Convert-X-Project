"""AI translation with deterministic safeguards.

Numbers, dates, e-mail addresses, URLs and ACRONYMS are swapped for placeholder tokens before the text goes to a
model, and every token must come back exactly once. A paragraph that fails this check is left in the original
language and reported, so the translation can never silently change a figure. Proper names are requested to stay
unchanged, but that cannot be verified when the target script differs; the report says so.
"""

from __future__ import annotations

import re

from app.ai import prompts
from app.ai.errors import AIInvalidOutput
from app.ai.provider_router import ProviderRouter
from app.ai.schemas import AIOptions, RouteInfo, Task

LANGUAGES = {"english": "English", "hindi": "Hindi", "marathi": "Marathi", "bengali": "Bengali", "tamil": "Tamil",
             "telugu": "Telugu", "gujarati": "Gujarati", "punjabi": "Punjabi", "urdu": "Urdu", "spanish": "Spanish",
             "french": "French", "german": "German", "arabic": "Arabic", "japanese": "Japanese", "chinese": "Chinese"}

_PROTECT = re.compile(
    r"https?://\S+|[\w.+-]+@[\w-]+\.[\w.-]+|"                            # urls, emails
    r"\d{1,4}[/\-.]\d{1,2}[/\-.]\d{1,4}|"                                  # dates
    r"[₹$€£]?\d[\d,]*(?:\.\d+)?%?|"                                        # numbers, money, percent
    r"\b[A-Z]{2,}[A-Z0-9]*\b")                                             # acronyms and codes
_MARK = re.compile(r"⟦N(\d+)⟧")
_LINE = re.compile(r"^<<(\d+)>>\s?(.*)$", re.S)


def protect(text: str) -> tuple[str, list[str]]:
    held: list[str] = []

    def sub(m: re.Match) -> str:
        held.append(m.group())
        return f"⟦N{len(held)}⟧"

    return _PROTECT.sub(sub, text), held


def restore(text: str, held: list[str]) -> str | None:
    """Returns None if any placeholder is missing, duplicated or invented."""
    found = [int(n) for n in _MARK.findall(text)]
    if sorted(found) != list(range(1, len(held) + 1)):
        return None
    return _MARK.sub(lambda m: held[int(m.group(1)) - 1], text)


async def translate_paragraphs(router: ProviderRouter, options: AIOptions, paragraphs: list[str], target: str, *,
                               sensitive: bool) -> tuple[list[str], dict]:
    key = target.strip().lower()
    if key not in LANGUAGES:
        raise AIInvalidOutput(f"Unsupported target language. Supported: {', '.join(LANGUAGES.values())}.")
    language = LANGUAGES[key]
    results = list(paragraphs)
    todo = [(i, p) for i, p in enumerate(paragraphs) if re.search(r"\w", p)]
    kept: list[int] = []
    route: RouteInfo | None = None
    translated = 0
    batch: list[tuple[int, str, list[str]]] = []

    async def flush() -> None:
        nonlocal route, translated
        if not batch:
            return
        payload = "\n".join(f"<<{n}>> {text}" for n, (_, text, _) in enumerate(batch))
        result, info = await router.chat(Task.TRANSLATE, prompts.translate_messages(payload, language), options,
                                         sensitive=sensitive, max_tokens=2048, temperature=0.1)
        route = route or info
        parts: dict[int, str] = {}
        current: int | None = None
        for line in result.text.splitlines():
            m = _LINE.match(line)
            if m:
                current = int(m.group(1)); parts[current] = m.group(2)
            elif current is not None:
                parts[current] += "\n" + line
        for n, (index, _, held) in enumerate(batch):
            restored = restore(parts.get(n, "").strip(), held) if n in parts else None
            if restored:
                results[index] = restored; translated += 1
            else:
                kept.append(index)
        batch.clear()

    size = 0
    for index, paragraph in todo:
        masked, held = protect(paragraph)
        if size + len(masked) > 1500 and batch:
            await flush(); size = 0
        batch.append((index, masked, held)); size += len(masked)
    await flush()
    report = {
        "target_language": language, "paragraphs_translated": translated, "paragraphs_kept_original": len(kept),
        "kept_original_indexes": kept[:50], "route": route.model_dump() if route else None,
        "verified": "Every number, date, e-mail, URL and acronym in translated paragraphs was checked to be unchanged.",
        "not_verified": "Names and technical terms are requested to stay unchanged; this cannot be checked automatically "
                        "when the target language uses a different script. Review the result before relying on it.",
    }
    return results, report
