"""Holds everything AI-related that lives for the lifetime of the app."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.ai import capabilities
from app.ai.chat import SessionStore
from app.ai.config import AISettings
from app.ai.provider_router import ProviderRouter
from app.ai.providers.base import Provider
from app.ai.providers.factory import build_providers


@dataclass
class AIRuntime:
    settings: AISettings
    local: Provider | None
    cloud: Provider | None
    router: ProviderRouter
    sessions: SessionStore
    caps: dict = field(default_factory=dict)

    @classmethod
    def create(cls, settings: AISettings | None = None, *, ollama_transport=None, cloud_transport=None) -> "AIRuntime":
        from app.ai.config import get_ai_settings

        settings = settings or get_ai_settings()
        local, cloud = build_providers(settings, ollama_transport=ollama_transport, cloud_transport=cloud_transport)
        return cls(settings, local, cloud, ProviderRouter(local, cloud), SessionStore(settings),
                   capabilities.detect(settings))
