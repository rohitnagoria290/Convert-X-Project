"""AI settings (CONVERTX_AI_* environment variables). API keys are SecretStr and never serialised."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class AISettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CONVERTX_AI_", env_file=".env", extra="ignore")

    enabled: bool = True

    # Local provider (Ollama). Operator-controlled; never taken from a request.
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_chat_model: str = "llama3.2:3b"
    ollama_embed_model: str = "nomic-embed-text"

    # Cloud provider: any OpenAI-compatible API (Groq, OpenAI, OpenRouter, vLLM, ...).
    cloud_provider: Literal["none", "groq", "openai", "custom"] = "none"
    cloud_base_url: str = ""  # required for "custom"; presets fill it for groq/openai
    cloud_api_key: SecretStr = SecretStr("")
    cloud_chat_model: str = ""
    cloud_embed_model: str = ""
    cloud_transcribe_model: str = ""
    cloud_tts_model: str = ""

    request_timeout_seconds: float = Field(60.0, ge=2, le=600)
    health_cache_seconds: float = Field(15.0, ge=0, le=300)

    # Context and abuse limits
    max_context_chars: int = Field(24_000, ge=2_000, le=400_000)
    max_question_chars: int = Field(2_000, ge=100, le=20_000)
    max_extract_chars: int = Field(2_000_000, ge=10_000)
    max_chat_sessions: int = Field(200, ge=1)
    session_ttl_minutes: int = Field(60, ge=1, le=24 * 60)
    max_files_per_session: int = Field(5, ge=1, le=20)
    max_history_messages: int = Field(40, ge=2, le=500)

    # Public base URL used to build share/QR links (e.g. https://convert.example.com or http://192.168.1.5:8000)
    public_base_url: str = ""
    max_share_minutes: int = Field(60, ge=1, le=24 * 60)

    @property
    def resolved_cloud_base_url(self) -> str:
        presets = {"groq": "https://api.groq.com/openai/v1", "openai": "https://api.openai.com/v1"}
        return (self.cloud_base_url or presets.get(self.cloud_provider, "")).rstrip("/")

    @property
    def cloud_configured(self) -> bool:
        return (
            self.cloud_provider != "none"
            and bool(self.resolved_cloud_base_url)
            and bool(self.cloud_api_key.get_secret_value())
            and bool(self.cloud_chat_model)
        )


@lru_cache
def get_ai_settings() -> AISettings:
    return AISettings()
