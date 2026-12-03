from __future__ import annotations

import httpx

from app.ai.config import AISettings
from app.ai.providers.cloud_provider import OpenAICompatProvider
from app.ai.providers.ollama_provider import OllamaProvider


def build_providers(settings: AISettings, *, ollama_transport: httpx.AsyncBaseTransport | None = None,
                    cloud_transport: httpx.AsyncBaseTransport | None = None):
    """Returns (local, cloud). Either may be None when disabled or not configured."""
    if not settings.enabled:
        return None, None
    local = OllamaProvider(settings.ollama_url, settings.ollama_chat_model, settings.ollama_embed_model,
                           settings.request_timeout_seconds, settings.health_cache_seconds, ollama_transport)
    cloud = None
    if settings.cloud_configured:
        cloud = OpenAICompatProvider(
            settings.cloud_provider, settings.resolved_cloud_base_url, settings.cloud_api_key.get_secret_value(),
            settings.cloud_chat_model, settings.cloud_embed_model, settings.request_timeout_seconds,
            settings.health_cache_seconds, cloud_transport,
        )
    return local, cloud
