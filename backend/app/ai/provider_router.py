"""Privacy-aware routing between the local (Ollama) and cloud (OpenAI-compatible) providers.

Hard rules, enforced here and nowhere else:
  * Document content is never sent to a cloud provider unless the request carries `cloud_consent`.
  * If the content contains personal data, cloud also needs `sensitive_cloud_consent`.
  * A failure of the local provider only falls back to cloud when both consents above allow it.
  * `provider="local"` never reaches the cloud, whatever happens.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.ai.errors import AIProviderError, AIProviderRateLimited, AIUnavailable, CloudConsentRequired
from app.ai.providers.base import Provider
from app.ai.schemas import AIOptions, LLMResult, Message, RouteInfo, Task


@dataclass
class Decision:
    provider: Provider
    reasons: list[str] = field(default_factory=list)

    def info(self, fallback: bool = False) -> RouteInfo:
        return RouteInfo(provider=self.provider.name, kind=self.provider.kind, model=self.provider.chat_model,
                         reasons=self.reasons, fallback_used=fallback)


# Tasks where a small local model is usually good enough vs. ones where it often is not.
_DEMANDING = {Task.TRANSLATE, Task.EXTRACT}


class ProviderRouter:
    def __init__(self, local: Provider | None, cloud: Provider | None) -> None:
        self.local = local
        self.cloud = cloud

    # -- consent -----------------------------------------------------------------------------
    def _check_cloud_allowed(self, options: AIOptions, sensitive: bool) -> None:
        if self.cloud is None:
            raise AIUnavailable("No cloud AI provider is configured on this server.")
        if not options.cloud_consent:
            raise CloudConsentRequired(
                "This would send your document's content to a cloud AI provider. "
                "Allow cloud processing for this request, or choose local AI.")
        if sensitive and not options.sensitive_cloud_consent:
            raise CloudConsentRequired(
                "This document appears to contain personal data (for example emails, phone or ID numbers). "
                "It is processed locally by default. To send it to the cloud anyway, confirm that explicitly, "
                "or redact it first with the Privacy Shield.")

    def _cloud_allowed(self, options: AIOptions, sensitive: bool) -> bool:
        try:
            self._check_cloud_allowed(options, sensitive)
            return True
        except (CloudConsentRequired, AIUnavailable):
            return False

    # -- selection ---------------------------------------------------------------------------
    async def choose(self, task: Task, options: AIOptions, *, sensitive: bool = False,
                     need_embeddings: bool = False) -> Decision:
        local_ok = await self._usable(self.local, need_embeddings)
        reasons: list[str] = []

        if options.provider == "local":
            if not local_ok:
                raise AIUnavailable(await self._why_unusable(self.local, need_embeddings, "Local AI (Ollama)"))
            return Decision(self.local, ["You chose local AI: the content stays on this machine."])  # type: ignore[arg-type]

        if options.provider == "cloud":
            self._check_cloud_allowed(options, sensitive)
            if not await self._usable(self.cloud, need_embeddings):
                raise AIUnavailable(await self._why_unusable(self.cloud, need_embeddings, "The cloud AI provider"))
            return Decision(self.cloud, ["You chose cloud AI and gave consent for this request."])  # type: ignore[arg-type]

        # auto: local first. Cloud only when local cannot do the job AND consent allows it.
        if local_ok:
            reasons.append("Local AI is available, so the content stays on this machine.")
            if task in _DEMANDING:
                reasons.append("Small local models can be weaker at this task; check the result carefully.")
            return Decision(self.local, reasons)  # type: ignore[arg-type]
        reasons.append("Local AI is not available.")
        if await self._usable(self.cloud, need_embeddings) and self._cloud_allowed(options, sensitive):
            reasons.append("Cloud AI was used because you gave consent for this request.")
            return Decision(self.cloud, reasons)  # type: ignore[arg-type]
        self._explain_no_route(options, sensitive)
        raise AIUnavailable("No AI provider is available.")

    def _explain_no_route(self, options: AIOptions, sensitive: bool) -> None:
        if self.cloud is not None and not options.cloud_consent:
            raise AIUnavailable("Local AI is not available. A cloud provider is configured, but it can only be used "
                                "with your explicit consent for this request.")
        if self.cloud is not None and sensitive and not options.sensitive_cloud_consent:
            raise CloudConsentRequired("Local AI is not available, and this document contains personal data, "
                                       "which is never sent to the cloud without separate confirmation.")

    async def _usable(self, provider: Provider | None, need_embeddings: bool) -> bool:
        if provider is None or not provider.configured:
            return False
        status = await provider.health()
        if not status.reachable:
            return False
        return status.embed_model_available if need_embeddings else status.chat_model_available

    async def _why_unusable(self, provider: Provider | None, need_embeddings: bool, label: str) -> str:
        if provider is None:
            return f"{label} is not configured."
        status = await provider.health()
        if not status.reachable:
            return f"{label} is not reachable. {status.detail}".strip()
        return f"{label} is missing a required model. {status.detail}".strip()

    # -- execution with permitted fallback ----------------------------------------------------
    async def chat(self, task: Task, messages: list[Message], options: AIOptions, *, sensitive: bool = False,
                   json_mode: bool = False, max_tokens: int = 1024, temperature: float = 0.1) -> tuple[LLMResult, RouteInfo]:
        decision = await self.choose(task, options, sensitive=sensitive)
        try:
            result = await decision.provider.chat(messages, json_mode=json_mode, max_tokens=max_tokens,
                                                  temperature=temperature)
            return result, decision.info()
        except (AIProviderError, AIUnavailable, AIProviderRateLimited):
            can_fall_back = (options.provider == "auto" and decision.provider.kind == "local"
                             and self.cloud is not None and self._cloud_allowed(options, sensitive)
                             and await self._usable(self.cloud, False))
            if not can_fall_back:
                raise
            fallback = Decision(self.cloud, ["Local AI failed; cloud was used because you consented."])  # type: ignore[arg-type]
            result = await fallback.provider.chat(messages, json_mode=json_mode, max_tokens=max_tokens,
                                                  temperature=temperature)
            return result, fallback.info(fallback=True)

    # -- advice for the UI -------------------------------------------------------------------
    async def recommend(self, task: Task) -> dict:
        local_ok = await self._usable(self.local, False)
        cloud_ok = await self._usable(self.cloud, False)
        if local_ok:
            choice, why = "local", "Local AI is ready; your files never leave this machine."
        elif cloud_ok:
            choice, why = "cloud", "Only cloud AI is ready. It needs your consent for each request."
        else:
            choice, why = "none", "No AI model is ready. Deterministic features still work."
        notes = []
        if task in _DEMANDING and local_ok and cloud_ok:
            notes.append("A larger cloud model may give better results for this task, but needs your consent.")
        return {"task": task.value, "recommended": choice, "reason": why, "notes": notes}
