"""Mock AI backends. No test ever talks to a real model or a paid API."""

from __future__ import annotations

import json

import httpx

from app.ai.config import AISettings
from app.ai.runtime import AIRuntime


class FakeBackend:
    """One handler that speaks both the Ollama and the OpenAI-compatible protocols and records every call."""

    def __init__(self, reply=None, models=("llama3.2:3b", "nomic-embed-text"), up=True, status=200) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.reply = reply or (lambda messages: "Mock answer.")
        self.models, self.up, self.status = list(models), up, status

    def transport(self) -> httpx.MockTransport:
        def handler(request: httpx.Request) -> httpx.Response:
            if not self.up:
                raise httpx.ConnectError("down")
            path = request.url.path
            body = json.loads(request.content) if request.content else {}
            self.calls.append((path, body))
            if self.status != 200 and path.endswith(("chat", "completions")):
                return httpx.Response(self.status, json={"error": "x"})
            if path.endswith("/api/tags"):
                return httpx.Response(200, json={"models": [{"name": m} for m in self.models]})
            if path.endswith("/models"):
                return httpx.Response(200, json={"data": [{"id": m} for m in self.models]})
            if path.endswith("/api/chat"):
                return httpx.Response(200, json={"message": {"content": self.reply(body["messages"])}})
            if path.endswith("/chat/completions"):
                return httpx.Response(200, json={"choices": [{"message": {"content": self.reply(body["messages"])}}]})
            if path.endswith("/api/embed"):
                return httpx.Response(200, json={"embeddings": [_vec(t) for t in body["input"]]})
            if path.endswith("/embeddings"):
                return httpx.Response(200, json={"data": [{"index": i, "embedding": _vec(t)} for i, t in enumerate(body["input"])]})
            return httpx.Response(404)
        return httpx.MockTransport(handler)

    @property
    def chat_calls(self) -> int:
        return sum(1 for p, _ in self.calls if p.endswith(("/api/chat", "/chat/completions")))


def _vec(text: str) -> list[float]:
    t = text.lower()
    return [float(t.count(w)) for w in ("invoice", "total", "name", "date", "refund")] + [0.1]


def runtime(local: FakeBackend | None = None, cloud: FakeBackend | None = None, **settings) -> AIRuntime:
    values = dict(ollama_url="http://ollama.test", health_cache_seconds=0)
    if cloud is not None:
        values.update(cloud_provider="custom", cloud_base_url="http://cloud.test/v1", cloud_api_key="sk-test-secret-123",
                      cloud_chat_model="cloud-chat", cloud_embed_model="cloud-embed")
    values.update(settings)
    ai = AISettings(_env_file=None, **values)
    return AIRuntime.create(ai, ollama_transport=local.transport() if local else httpx.MockTransport(lambda r: (_ for _ in ()).throw(httpx.ConnectError("down"))),
                            cloud_transport=cloud.transport() if cloud else None)
