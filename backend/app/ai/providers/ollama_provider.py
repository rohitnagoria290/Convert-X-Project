"""Local inference through Ollama (https://ollama.com). Nothing leaves the machine."""

from __future__ import annotations

import httpx

from app.ai.errors import AIProviderError, AIUnavailable
from app.ai.providers.base import Provider
from app.ai.schemas import LLMResult, Message, ProviderStatus


def _has_model(models: list[str], wanted: str) -> bool:
    if not wanted:
        return False
    names = {m for m in models} | {m.removesuffix(":latest") for m in models}
    return wanted in names or wanted.removesuffix(":latest") in names


class OllamaProvider(Provider):
    name = "ollama"
    kind = "local"

    def __init__(self, base_url: str, chat_model: str, embed_model: str, timeout: float,
                 health_cache_seconds: float = 15.0, transport: httpx.AsyncBaseTransport | None = None) -> None:
        super().__init__(health_cache_seconds)
        self._url = base_url.rstrip("/")
        self._chat_model = chat_model
        self._embed_model = embed_model
        self._timeout = timeout
        self._transport = transport

    configured = property(lambda self: bool(self._url))  # type: ignore[assignment]
    chat_model = property(lambda self: self._chat_model)  # type: ignore[assignment]
    embed_model = property(lambda self: self._embed_model)  # type: ignore[assignment]

    def _client(self, timeout: float | None = None) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=self._url, timeout=timeout or self._timeout, transport=self._transport)

    async def _check(self) -> ProviderStatus:
        try:
            async with self._client(timeout=min(5.0, self._timeout)) as client:
                response = await client.get("/api/tags")
            response.raise_for_status()
            models = [m.get("name", "") for m in response.json().get("models", [])]
        except (httpx.HTTPError, ValueError):
            return ProviderStatus(name=self.name, kind=self.kind, configured=True, reachable=False,
                                  chat_model=self._chat_model, embed_model=self._embed_model,
                                  detail="Ollama is not reachable. Start it with 'ollama serve'.")
        chat_ok, embed_ok = _has_model(models, self._chat_model), _has_model(models, self._embed_model)
        missing = [m for m, ok in ((self._chat_model, chat_ok), (self._embed_model, embed_ok)) if not ok]
        detail = "Ready." if not missing else "Missing models: " + ", ".join(f"ollama pull {m}" for m in missing)
        return ProviderStatus(name=self.name, kind=self.kind, configured=True, reachable=True,
                              chat_model=self._chat_model, chat_model_available=chat_ok,
                              embed_model=self._embed_model, embed_model_available=embed_ok,
                              models=models[:50], detail=detail)

    async def chat(self, messages: list[Message], *, json_mode: bool = False, max_tokens: int = 1024,
                   temperature: float = 0.1) -> LLMResult:
        payload: dict = {
            "model": self._chat_model, "stream": False,
            "messages": [m.model_dump() for m in messages],
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        if json_mode:
            payload["format"] = "json"
        try:
            async with self._client() as client:
                response = await client.post("/api/chat", json=payload)
        except httpx.TimeoutException:
            raise AIProviderError("The local model took too long to answer.") from None
        except httpx.HTTPError:
            raise AIUnavailable("Ollama is not reachable. Start it with 'ollama serve'.") from None
        if response.status_code == 404:
            raise AIUnavailable(f"The local model '{self._chat_model}' is not installed. Run: ollama pull {self._chat_model}")
        if response.status_code >= 400:
            raise AIProviderError("The local model returned an error.")
        try:
            text = response.json()["message"]["content"]
        except (KeyError, ValueError, TypeError):
            raise AIProviderError("The local model returned an unreadable response.") from None
        return LLMResult(text=text, provider=self.name, kind="local", model=self._chat_model)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        try:
            async with self._client() as client:
                response = await client.post("/api/embed", json={"model": self._embed_model, "input": texts})
        except httpx.HTTPError:
            raise AIUnavailable("Ollama is not reachable for embeddings.") from None
        if response.status_code == 404:
            raise AIUnavailable(f"The embedding model '{self._embed_model}' is not installed. "
                                f"Run: ollama pull {self._embed_model}")
        if response.status_code >= 400:
            raise AIProviderError("The embedding model returned an error.")
        try:
            vectors = response.json()["embeddings"]
            if len(vectors) != len(texts):
                raise ValueError
        except (KeyError, ValueError, TypeError):
            raise AIProviderError("The embedding model returned an unreadable response.") from None
        return vectors
