"""Schema for GET /api/tools: the catalogue the frontend renders its tool cards and forms from."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Category = Literal["image", "pdf", "document", "data"]
Scalar = str | int | bool


class Choice(BaseModel):
    value: str
    label: str


class OptionSpec(BaseModel):
    name: str
    label: str
    type: Literal["select", "number", "text", "checkbox", "color"]
    default: Scalar | None = None
    choices: list[Choice] | None = None
    min: int | None = None
    max: int | None = None
    placeholder: str | None = None
    help: str | None = None
    required: bool = False
    # Show this option only while another option has one of these values.
    visible_when: dict[str, list[str]] | None = None
    # Choices are loaded from the file itself via the tool's inspect endpoint.
    source: Literal["xlsx_sheets"] | None = None


class ToolSpec(BaseModel):
    id: str
    name: str
    description: str
    categories: list[Category] = Field(description="First entry is the primary category.")
    from_format: str
    to_format: str
    endpoint: str
    method: Literal["POST"] = "POST"
    inspect_endpoint: str | None = None
    accept: list[str]
    multiple: bool = False
    min_files: int = 1
    max_files: int = 1
    options: list[OptionSpec] = Field(default_factory=list)
    # Option values always sent with the request (not shown to the user).
    fixed_values: dict[str, Scalar] = Field(default_factory=dict)
    # At least one of these options must be filled in before the tool can run.
    require_one_of: list[str] = Field(default_factory=list)
    output: Literal["file", "info"] = "file"
    badge: Literal["lossy", "best-effort"] | None = None
    caution: str | None = None
    keywords: list[str] = Field(default_factory=list)
    popular: bool = False
    available: bool = True
    unavailable_reason: str | None = None


class ToolsResponse(BaseModel):
    tools: list[ToolSpec]
    max_upload_bytes: int
    result_ttl_minutes: int
    delete_after_download: bool
