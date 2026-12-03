"""Chat with Files: isolated, expiring, in-memory sessions with retrieval-grounded answers."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass, field
from threading import Lock

from app.ai import privacy, prompts
from app.ai.config import AISettings
from app.ai.errors import AIUnavailable, SessionNotFound
from app.ai.extract import ExtractedDoc
from app.ai.provider_router import ProviderRouter
from app.ai.rag import VectorStore, chunk_document
from app.ai.schemas import AIOptions, Message, RouteInfo, Task
from app.core.exceptions import InvalidOption

NOT_FOUND = "I could not find this in the uploaded documents."


@dataclass
class Session:
    sid: str
    token_hash: str
    created: float
    last_used: float
    store: VectorStore = field(default_factory=VectorStore)
    docs: dict[str, dict] = field(default_factory=dict)
    history: list[dict] = field(default_factory=list)  # {role, content, sources?, route?}
    sensitive: bool = False
    dense: bool = False  # True only if every chunk has an embedding


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class SessionStore:
    def __init__(self, settings: AISettings, clock=time.monotonic) -> None:
        self.settings = settings
        self._clock = clock
        self._sessions: dict[str, Session] = {}
        self._lock = Lock()

    def create(self) -> tuple[str, str]:
        with self._lock:
            self._purge_locked()
            if len(self._sessions) >= self.settings.max_chat_sessions:
                raise AIUnavailable("Too many active chat sessions. Please try again in a few minutes.")
            sid, token = secrets.token_urlsafe(16), secrets.token_urlsafe(32)
            now = self._clock()
            self._sessions[sid] = Session(sid, _hash(token), now, now)
            return sid, token

    def get(self, sid: str, token: str) -> Session:
        """Returns the session only for the holder of its secret token. All failures look identical."""
        with self._lock:
            self._purge_locked()
            session = self._sessions.get(sid)
            if session is None or not hmac.compare_digest(session.token_hash, _hash(token or "")):
                raise SessionNotFound("This chat session does not exist or has expired.")
            session.last_used = self._clock()
            return session

    def delete(self, sid: str, token: str) -> None:
        self.get(sid, token)
        with self._lock:
            self._sessions.pop(sid, None)

    def _purge_locked(self) -> None:
        cutoff = self._clock() - self.settings.session_ttl_minutes * 60
        for sid in [s for s, v in self._sessions.items() if v.last_used < cutoff]:
            del self._sessions[sid]

    def count(self) -> int:
        with self._lock:
            return len(self._sessions)


async def add_document(session: Session, doc: ExtractedDoc, router: ProviderRouter, options: AIOptions,
                       settings: AISettings) -> dict:
    if doc.name in session.docs:
        raise InvalidOption("A file with this name is already in the chat. Rename it or remove the old one first.")
    if len(session.docs) >= settings.max_files_per_session:
        raise InvalidOption(f"A chat can hold up to {settings.max_files_per_session} files.")
    if doc.char_count == 0:
        raise InvalidOption("No readable text was found in this file" +
                            (" (it looks scanned; run OCR first)." if doc.scanned_pages else "."))
    sensitive = privacy.has_sensitive(doc)
    chunks = chunk_document(doc)
    note = "Search uses keyword matching."
    try:  # dense retrieval is a bonus; it uses the router so cloud embedding still needs consent
        decision = await router.choose(Task.EMBED, options, sensitive=sensitive, need_embeddings=True)
        vectors: list[list[float]] = []
        for i in range(0, len(chunks), 32):
            vectors += await decision.provider.embed([c.text for c in chunks[i:i + 32]])
        for c, v in zip(chunks, vectors):
            c.vector = v
        session.dense = True
        note = f"Search uses keywords plus {decision.provider.kind} embeddings ({decision.provider.embed_model})."
    except Exception:
        session.dense = False
    session.store.add(chunks)
    session.sensitive = session.sensitive or sensitive
    info = {"name": doc.name, "pages": doc.page_count, "chunks": len(chunks), "characters": doc.char_count,
            "sensitive": sensitive, "warnings": doc.warnings, "retrieval": note}
    session.docs[doc.name] = info
    return info


async def ask(session: Session, question: str, router: ProviderRouter, options: AIOptions, settings: AISettings) -> dict:
    question = (question or "").strip()
    if not question:
        raise InvalidOption("Please type a question.")
    if len(question) > settings.max_question_chars:
        raise InvalidOption(f"Questions can be up to {settings.max_question_chars} characters.")
    if not session.docs:
        raise InvalidOption("Add at least one document to the chat first.")

    query_vector = None
    if session.dense:
        try:
            decision = await router.choose(Task.EMBED, options, sensitive=session.sensitive, need_embeddings=True)
            query_vector = (await decision.provider.embed([question]))[0]
        except Exception:
            query_vector = None
    hits = session.store.search(question, k=6, query_vector=query_vector)
    sources = [{"label": c.label, "snippet": c.text[:240], "score": round(s, 3)} for c, s in hits]

    session.history.append({"role": "user", "content": question})
    if not hits:  # nothing relevant: do not let a model improvise
        answer, route, mode = NOT_FOUND, None, "no_match"
    else:
        budget, excerpts = settings.max_context_chars, []
        for c, _ in hits:
            if budget - len(c.text) < 0:
                break
            excerpts.append((c.label, c.text)); budget -= len(c.text)
        history = [Message(role=m["role"], content=m["content"]) for m in session.history[-7:-1]]
        messages = prompts.chat_messages(question, excerpts, history)
        try:
            result, info = await router.chat(Task.CHAT, messages, options, sensitive=session.sensitive, max_tokens=700)
            answer, route, mode = result.text.strip() or NOT_FOUND, info, "ai"
        except (AIUnavailable,) as exc:
            # No model reachable: show the retrieved passages instead of pretending to answer.
            lead = f"No AI model is available ({exc.args[0] if exc.args else 'unavailable'}). Most relevant passages:\n\n"
            answer = lead + "\n\n".join(f"[{c.label}] {c.text[:400]}" for c, _ in hits[:3])
            route, mode = None, "extractive"
    entry = {"role": "assistant", "content": answer, "sources": sources if hits else [], "mode": mode,
             "route": route.model_dump() if isinstance(route, RouteInfo) else None}
    session.history.append(entry)
    del session.history[:-settings.max_history_messages]
    return entry
