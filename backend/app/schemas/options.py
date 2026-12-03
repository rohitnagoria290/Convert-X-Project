"""Typed option models for every tool.

Each model is the single source of truth for an endpoint's form fields: names,
types, defaults and limits are enforced by FastAPI through `form_model()`, and
the tool catalogue in `services/tool_registry.py` mirrors these defaults
(a test fails if they ever drift apart).
"""

from __future__ import annotations

from typing import Annotated, Callable, Literal, TypeVar
import inspect

from fastapi import Form
from pydantic import BaseModel, Field

M = TypeVar("M", bound=BaseModel)
HEX_COLOR = r"^#[0-9a-fA-F]{6}$"


def form_model(model: type[M]) -> Callable[..., M]:
    """Build a FastAPI dependency that reads `model`'s fields from multipart form data.

    FastAPI cannot combine a Pydantic form model with UploadFile parameters
    directly, so the model's fields are exposed as individual Form() parameters
    (constraints included) and the model is rebuilt from them.
    """
    params = []
    for name, field in model.model_fields.items():
        annotation = Annotated[(field.annotation, *field.metadata, Form())]
        default = inspect.Parameter.empty if field.is_required() else field.default
        params.append(inspect.Parameter(name, inspect.Parameter.KEYWORD_ONLY, default=default, annotation=annotation))

    def dependency(**kwargs) -> M:
        return model(**kwargs)

    dependency.__signature__ = inspect.Signature(params)  # type: ignore[attr-defined]
    dependency.__name__ = f"{model.__name__}Form"
    return dependency


class ImageOptions(BaseModel):
    # "same" keeps the source format (BMP sources are saved as PNG because BMP output is not offered).
    target_format: Literal["same", "png", "jpg", "webp"]
    quality: int = Field(85, ge=1, le=100)
    width: int | None = Field(None, ge=1, le=16000)
    height: int | None = Field(None, ge=1, le=16000)
    keep_aspect: bool = True
    background: str = Field("#ffffff", pattern=HEX_COLOR)


class ImagesToPdfOptions(BaseModel):
    page_size: Literal["fit", "a4"] = "fit"
    quality: int = Field(90, ge=40, le=100)


class PdfMergeOptions(BaseModel):
    pass


class PdfSplitOptions(BaseModel):
    mode: Literal["ranges", "each_page"] = "ranges"
    ranges: str = Field("", max_length=500)


class PdfExtractOptions(BaseModel):
    pages: str = Field(..., min_length=1, max_length=500)


class PdfToImagesOptions(BaseModel):
    format: Literal["png", "jpg"] = "png"
    dpi: int = Field(150, ge=72, le=300)
    pages: str = Field("all", max_length=500)


class PdfCompressOptions(BaseModel):
    level: Literal["lossless", "balanced", "strong"] = "lossless"


class PdfToTextOptions(BaseModel):
    page_markers: bool = False


class NoOptions(BaseModel):
    pass


class TxtToPdfOptions(BaseModel):
    page_size: Literal["a4", "letter"] = "a4"
    font_size: int = Field(10, ge=7, le=18)


class CsvToXlsxOptions(BaseModel):
    delimiter: Literal["auto", ",", ";", "\t", "|"] = "auto"
    type_handling: Literal["text", "auto"] = "auto"


class XlsxToCsvOptions(BaseModel):
    sheet: str = Field("", max_length=255)  # "" = first sheet, "__all__" = every sheet as a ZIP
    delimiter: Literal[",", ";", "\t", "|"] = ","
    utf8_bom: bool = False
    escape_formulas: bool = False


class JsonToCsvOptions(BaseModel):
    delimiter: Literal[",", ";", "\t", "|"] = ","
    utf8_bom: bool = False
    escape_formulas: bool = False


class CsvToJsonOptions(BaseModel):
    delimiter: Literal["auto", ",", ";", "\t", "|"] = "auto"
    type_handling: Literal["text", "auto"] = "text"
    pretty: bool = True


class JsonFormatOptions(BaseModel):
    mode: Literal["pretty", "minify"] = "pretty"
    indent: Literal["2", "4", "tab"] = "2"
