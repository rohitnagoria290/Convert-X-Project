"""Application settings, read from CONVERTX_* environment variables or a .env file."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

MB = 1024 * 1024


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CONVERTX_", env_file=".env", extra="ignore")

    # Comma-separated in the environment, e.g. "http://localhost:5173,https://app.example.com"
    allowed_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    # Upload limits
    max_upload_mb: int = Field(50, ge=1, le=1024)
    max_request_mb: int = Field(100, ge=1, le=4096)
    max_files_per_request: int = Field(20, ge=1, le=100)

    # Result lifetime
    result_ttl_minutes: int = Field(15, ge=1, le=24 * 60)
    delete_after_download: bool = True

    # Resource limits
    max_image_pixels: int = Field(50_000_000, ge=1_000_000)
    max_output_dimension: int = Field(16_000, ge=100)
    max_pdf_pages: int = Field(300, ge=1)
    max_decompressed_mb: int = Field(200, ge=1)
    conversion_timeout_seconds: int = Field(60, ge=5, le=900)
    max_concurrent_conversions: int = Field(3, ge=1, le=64)

    # Abuse protection (per client IP, per process)
    rate_limit_per_minute: int = Field(30, ge=1)

    # Optional external dependency
    libreoffice_path: str | None = None

    # Where per-job working directories are created. A fresh "convertx-*" directory is
    # made inside this base on every start and removed on shutdown.
    temp_dir: Path | None = None

    enable_docs: bool = True

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip().rstrip("/") for item in value.split(",") if item.strip()]
        return value

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * MB

    @property
    def max_request_bytes(self) -> int:
        return self.max_request_mb * MB

    @property
    def max_decompressed_bytes(self) -> int:
        return self.max_decompressed_mb * MB

    @property
    def result_ttl_seconds(self) -> int:
        return self.result_ttl_minutes * 60


@lru_cache
def get_settings() -> Settings:
    return Settings()
