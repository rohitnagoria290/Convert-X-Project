"""Retrieval for Chat with Files.

Chunks keep their page/section reference. Retrieval is BM25 (always available, no model needed); when an
embedding model is reachable, dense vectors are blended in. The store is in-memory and per chat session.
ChromaDB was deliberately not added: the corpus per session is small, and a pure-Python store avoids a heavy
dependency. VectorStore is a thin interface so a Chroma-backed class can replace it.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field

from app.ai.extract import ExtractedDoc

_TOKEN = re.compile(r"\w+", re.UNICODE)
CHUNK_TARGET = 900
CHUNK_OVERLAP = 120


@dataclass
class Chunk:
    doc: str
    ref: str
    text: str
    tokens: Counter = field(default_factory=Counter)
    vector: list[float] | None = None

    @property
    def label(self) -> str:
        return f"{self.doc} {self.ref}"


def tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN.findall(text) if len(t) > 1]


def chunk_document(doc: ExtractedDoc) -> list[Chunk]:
    chunks: list[Chunk] = []
    for section in doc.sections:
        text, start = section.text.strip(), 0
        while start < len(text):
            end = min(len(text), start + CHUNK_TARGET)
            if end < len(text):  # prefer to break at a sentence or line end
                cut = max(text.rfind("\n", start, end), text.rfind(". ", start, end))
                end = cut + 1 if cut > start + CHUNK_TARGET // 2 else end
            piece = text[start:end].strip()
            if piece:
                chunks.append(Chunk(doc.name, section.ref, piece, Counter(tokenize(piece))))
            if end >= len(text):
                break
            start = max(end - CHUNK_OVERLAP, start + 1)
    return chunks


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class VectorStore:
    def __init__(self) -> None:
        self.chunks: list[Chunk] = []

    def add(self, chunks: list[Chunk]) -> None:
        self.chunks.extend(chunks)

    def remove_doc(self, name: str) -> None:
        self.chunks = [c for c in self.chunks if c.doc != name]

    def search(self, query: str, k: int = 5, query_vector: list[float] | None = None) -> list[tuple[Chunk, float]]:
        if not self.chunks:
            return []
        q = tokenize(query)
        if not q and query_vector is None:
            return []
        n = len(self.chunks)
        avg = sum(sum(c.tokens.values()) for c in self.chunks) / n or 1
        df = Counter()
        for c in self.chunks:
            for t in set(q):
                if t in c.tokens:
                    df[t] += 1
        scored: list[tuple[Chunk, float]] = []
        for c in self.chunks:
            length = sum(c.tokens.values()) or 1
            bm25 = 0.0
            for t in set(q):
                f = c.tokens.get(t, 0)
                if f:
                    idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                    bm25 += idf * (f * 2.2) / (f + 1.2 * (0.25 + 0.75 * length / avg))
            dense = _cosine(query_vector, c.vector) if (query_vector and c.vector) else 0.0
            scored.append((c, bm25, dense))  # type: ignore[arg-type]
        max_bm = max((s[1] for s in scored), default=0) or 1
        out = []
        for c, bm, de in scored:  # type: ignore[misc]
            score = (bm / max_bm) * (0.5 if query_vector else 1.0) + (max(de, 0) * 0.5 if query_vector else 0)
            if bm > 0 or de > 0.3:
                out.append((c, score))
        out.sort(key=lambda x: x[1], reverse=True)
        return out[:k]
