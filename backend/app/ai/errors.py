"""AI-specific errors. They reuse the existing {"error": {code, message}} envelope."""

from app.core.exceptions import ConvertXError


class AIUnavailable(ConvertXError):
    status_code = 503
    code = "ai_unavailable"


class CloudConsentRequired(ConvertXError):
    status_code = 403
    code = "cloud_consent_required"


class AIProviderError(ConvertXError):
    status_code = 502
    code = "ai_provider_error"


class AIProviderRateLimited(ConvertXError):
    status_code = 429
    code = "ai_provider_rate_limited"


class AIInvalidOutput(ConvertXError):
    """The model answered, but not in the structure we require. Its output is discarded."""

    status_code = 502
    code = "ai_invalid_output"


class SessionNotFound(ConvertXError):
    status_code = 404
    code = "session_not_found"
