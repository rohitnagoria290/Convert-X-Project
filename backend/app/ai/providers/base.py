from __future__ import annotations

import time
from abc import ABC, abstractmethod

from app.ai.schemas import LLMResult, Message, ProviderStatus


class Provider(ABC):
    name: str
    kind: str  # "local" | "cloud"

    def __init__(self, health_cache_seconds: float = 15.0) -> None:
        self._health_ttl = health_cache_seconds
        self._health: tuple[float, ProviderStatus] | None = None

    @property
    @abstractmethod
    def configured(self) -> bool: ...

    @property
    @abstractmethod
    def chat_model(self) -> str: ...

    @property
    @abstractmethod
    def embed_model(self) -> str: ...

    @abstractmethod
    async def _check(self) -> ProviderStatus: ...

    @abstractmethod
    async def chat(self, messages: list[Message], *, json_mode: bool = False, max_tokens: int = 1024,
                   temperature: float = 0.1) -> LLMResult: ...

    @abstractmethod
    async def embed(self, texts: list[str]) -> list[list[float]]: ...

    async def health(self, force: bool = False) -> ProviderStatus:
        now = time.monotonic()
        if not force and self._health and now - self._health[0] < self._health_ttl:
            return self._health[1]
        try:
            status = await self._check()
        except Exception as exc:  # health must never raise
            status = ProviderStatus(name=self.name, kind=self.kind, configured=self.configured, reachable=False,
                                    chat_model=self.chat_model, embed_model=self.embed_model,
                                    detail=f"Health check failed ({type(exc).__name__}).")
        self._health = (now, status)
        return status

    def forget_health(self) -> None:
        self._health = None
