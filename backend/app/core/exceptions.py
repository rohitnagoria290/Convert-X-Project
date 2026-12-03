"""Domain errors and the single JSON error envelope the API returns.

Every error response looks like:
    {"error": {"code": "<machine_code>", "message": "<human text>", "details": {...}}}

Messages are written for end users and must never contain file contents or
server filesystem paths.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("convertx")


class ConvertXError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class UnsupportedFileType(ConvertXError):
    status_code = 415
    code = "unsupported_file_type"


class FileTooLarge(ConvertXError):
    status_code = 413
    code = "file_too_large"


class InvalidFile(ConvertXError):
    """The file has an accepted extension but its content is unreadable or corrupt."""

    status_code = 422
    code = "invalid_file"


class EncryptedPdf(InvalidFile):
    code = "pdf_encrypted"


class OutputTooLarge(ConvertXError):
    status_code = 422
    code = "output_too_large"


class InvalidOption(ConvertXError):
    status_code = 422
    code = "invalid_option"


class TooManyFiles(ConvertXError):
    status_code = 422
    code = "invalid_file_count"


class ToolUnavailable(ConvertXError):
    status_code = 503
    code = "tool_unavailable"


class ServerBusy(ConvertXError):
    status_code = 503
    code = "server_busy"


class ConversionTimeout(ConvertXError):
    status_code = 504
    code = "conversion_timeout"


class ConversionFailed(ConvertXError):
    status_code = 500
    code = "conversion_failed"


class RateLimited(ConvertXError):
    status_code = 429
    code = "rate_limited"


class DownloadNotFound(ConvertXError):
    status_code = 404
    code = "download_not_found"


class DownloadExpired(ConvertXError):
    status_code = 410
    code = "download_expired"


def error_response(status: int, code: str, message: str, details: dict[str, Any] | None = None,
                   headers: dict[str, str] | None = None) -> JSONResponse:
    body = {"error": {"code": code, "message": message, "details": details or {}}}
    return JSONResponse(body, status_code=status, headers=headers)


def _describe_validation_errors(exc: RequestValidationError) -> tuple[str, dict[str, Any]]:
    fields: dict[str, str] = {}
    for err in exc.errors():
        loc = [str(part) for part in err.get("loc", ()) if part not in ("body", "query")]
        name = ".".join(loc) or "request"
        fields[name] = str(err.get("msg", "Invalid value"))
    if not fields:
        return "The request was not valid.", {}
    first_name, first_msg = next(iter(fields.items()))
    if first_msg == "Field required":
        message = f"Missing required field: {first_name}."
    else:
        message = f"Invalid value for '{first_name}': {first_msg}"
    return message, {"fields": fields}


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ConvertXError)
    async def _convertx(_: Request, exc: ConvertXError) -> JSONResponse:
        headers = {"Retry-After": "30"} if isinstance(exc, (RateLimited, ServerBusy)) else None
        return error_response(exc.status_code, exc.code, exc.message, exc.details, headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        message, details = _describe_validation_errors(exc)
        return error_response(422, "invalid_request", message, details)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return error_response(exc.status_code, code, str(exc.detail))

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
        # Log only the exception type: messages can echo parts of user documents.
        logger.error("Unhandled %s", type(exc).__name__)
        return error_response(500, "internal_error", "Something went wrong on the server. Please try again.")
