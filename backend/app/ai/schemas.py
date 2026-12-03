"""Shared AI data structures."""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class Task(str, Enum):
    CHAT = "chat"
    SUMMARIZE = "summarize"
    EXTRACT = "extract"
    PLAN = "plan"
    TRANSLATE = "translate"
    CLASSIFY = "classify"
    NAME = "name"
    EMBED = "embed"


class Message(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class LLMResult(BaseModel):
    text: str
    provider: str
    kind: Literal["local", "cloud"]
    model: str


class ProviderStatus(BaseModel):
    name: str
    kind: Literal["local", "cloud"]
    configured: bool
    reachable: bool
    chat_model: str = ""
    chat_model_available: bool = False
    embed_model: str = ""
    embed_model_available: bool = False
    models: list[str] = Field(default_factory=list)
    detail: str = ""


class RouteInfo(BaseModel):
    """Provenance shown to the user with every AI answer: what ran, where, and why."""

    provider: str
    kind: Literal["local", "cloud"]
    model: str
    reasons: list[str] = Field(default_factory=list)
    fallback_used: bool = False


class AIOptions(BaseModel):
    """Per-request AI preferences. Cloud use is opt-in on every request."""

    provider: Literal["auto", "local", "cloud"] = "auto"
    cloud_consent: bool = False
    # Needed in addition to cloud_consent when the content contains personal data.
    sensitive_cloud_consent: bool = False
