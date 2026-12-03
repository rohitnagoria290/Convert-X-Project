"""Cloud inference through any OpenAI-compatible API (Groq, OpenAI, OpenRouter, vLLM, ...).

The API key is held server-side only. It is sent as a Bearer header and never logged or returned.
"""

from __future__ import annotations

import httpx

from app.ai.errors import AIProviderError, AIProviderRateLimited, AIUnavailable
from app.ai.providers.base import Provider
from app.ai.schemas import LLMResult, Message, ProviderStatus


class OpenAICompatProvider(Provider):
    kind = "cloud"

    def __init__(self, name: str, base_url: str, api_key: str, chat_model: str, embed_model: str,
                 timeout: float, health_cache_seconds: float = 15.0,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        super().__init__(health_cache_seconds)
        self.name = name
        self._url = base_url.rstrip("/")
        self._key = api_key
        self._chat_model = chat_model
        self._embed_model = embed_model
        self._timeout = timeout
        self._transport = transport

    configured = property(lambda self: bool(self._url and self._key and self._chat_model))  # type: ignore[assignment]
    chat_model = property(lambda self: self._chat_model)  # type: ignore[assignment]
    embed_model = property(lambda self: self._embed_model)  # type: ignore[assignment]

    def _client(self, timeout: float | None = None) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=self._url, timeout=timeout or self._timeout, transport=self._transport,
                                 headers={"Authorization": f"Bearer {self._key}"})

    @staticmethod
    def _raise_for(response: httpx.Response) -> None:
        if response.status_code == 429:
            retry = response.headers.get("retry-after", "")
            hint = f" Try again in about {retry} seconds." if retry.isdigit() else " Try again shortly."
            raise AIProviderRateLimited("The cloud AI provider is rate-limiting requests." + hint)
        if response.status_code in (401, 403):
            raise AIUnavailable("The cloud AI provider rejected the configured API key.")
        if response.status_code >= 400:
            raise AIProviderError("The cloud AI provider returned an error.")

    async def _check(self) -> ProviderStatus:
        base = dict(name=self.name, kind=self.kind, configured=self.configured,
                    chat_model=self._chat_model, embed_model=self._embed_model)
        if not self.configured:
            return ProviderStatus(**base, reachable=False, detail="Not configured (no API key or model).")
        try:
            async with self._client(timeout=min(8.0, self._timeout)) as client:
                response = await client.get("/models")
        except httpx.HTTPError:
            return ProviderStatus(**base, reachable=False, detail="The cloud provider is not reachable.")
        if response.status_code in (401, 403):
            return ProviderStatus(**base, reachable=True, detail="The API key was rejected.")
        models: list[str] = []
        if response.status_code == 200:
            try:
                models = [m.get("id", "") for m in response.json().get("data", [])]
            except (ValueError, AttributeError):
                models = []
        known = bool(models)
        chat_ok = (self._chat_model in models) if known else True  # some gateways do not list models
        embed_ok = bool(self._embed_model) and ((self._embed_model in models) if known else True)
        detail = "Ready." if chat_ok else f"Model '{self._chat_model}' was not listed by the provider."
        return ProviderStatus(**base, reachable=True, chat_model_available=chat_ok, embed_model_available=embed_ok,
                              models=models[:50], detail=detail)

    async def chat(self, messages: list[Message], *, json_mode: bool = False, max_tokens: int = 1024,
                   temperature: float = 0.1) -> LLMResult:
        if not self.configured:
            raise AIUnavailable("The cloud AI provider is not configured.")
        payload: dict = {"model": self._chat_model, "messages": [m.model_dump() for m in messages],
                         "temperature": temperature, "max_tokens": max_tokens}
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        try:
            async with self._client() as client:
                response = await client.post("/chat/completions", json=payload)
        except httpx.TimeoutException:
            raise AIProviderError("The cloud AI provider took too long to answer.") from None
        except httpx.HTTPError:
            raise AIUnavailable("The cloud AI provider is not reachable.") from None
        self._raise_for(response)
        try:
            text = response.json()["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, ValueError, TypeError):
            raise AIProviderError("The cloud AI provider returned an unreadable response.") from None
        return LLMResult(text=text, provider=self.name, kind="cloud", model=self._chat_model)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not (self.configured and self._embed_model):
            raise AIUnavailable("The cloud provider has no embedding model configured.")
        try:
            async with self._client() as client:
                response = await client.post("/embeddings", json={"model": self._embed_model, "input": texts})
        except httpx.HTTPError:
            raise AIUnavailable("The cloud AI provider is not reachable.") from None
        self._raise_for(response)
        try:
            vectors = [item["embedding"] for item in sorted(response.json()["data"], key=lambda d: d["index"])]
            if len(vectors) != len(texts):
                raise ValueError
        except (KeyError, ValueError, TypeError):
            raise AIProviderError("The cloud AI provider returned an unreadable embedding response.") from None
        return vectors

    # Used by the audio features (speech-to-text / text-to-speech) through the same key.
    async def raw_post(self, path: str, **kwargs) -> httpx.Response:
        async with self._client() as client:
            return await client.post(path, **kwargs)
