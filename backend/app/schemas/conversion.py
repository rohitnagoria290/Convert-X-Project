"""Response models shared by the API."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ConversionResult(BaseModel):
    """Returned after a conversion has *actually completed* on the server."""

    conversion_id: str = Field(description="Unguessable reference used to download the result.")
    download_url: str
    filename: str
    media_type: str
    size_bytes: int
    expires_at: datetime
    notes: list[str] = Field(default_factory=list, description="Warnings or facts the user should know.")
    stats: dict[str, str | int | float | bool] = Field(default_factory=dict)


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    error: ErrorBody


class HealthResponse(BaseModel):
    status: str
    version: str


class PdfInfo(BaseModel):
    file_size: int
    encrypted: bool
    page_count: int | None = None
    pdf_version: str | None = None
    page_size_points: tuple[float, float] | None = None
    page_size_name: str | None = None
    has_text_layer: bool | None = None
    title: str | None = None
    author: str | None = None
    subject: str | None = None
    creator: str | None = None
    producer: str | None = None
    created: str | None = None
    modified: str | None = None
    notes: list[str] = Field(default_factory=list)


class SheetInfo(BaseModel):
    name: str
    rows: int | None = None
    columns: int | None = None


class WorkbookInfo(BaseModel):
    sheets: list[SheetInfo]
