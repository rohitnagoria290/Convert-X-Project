"""Shared FastAPI dependencies and typed form-option aliases."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import Depends, Request

from app.schemas import options as opt
from app.schemas.conversion import ErrorResponse
from app.services.conversion_service import ConversionService


def get_conversions(request: Request) -> ConversionService:
    return request.app.state.conversions


Conversions = Annotated[ConversionService, Depends(get_conversions)]


def _form(model: type) -> Any:
    return Annotated[model, Depends(opt.form_model(model))]


ImageForm = _form(opt.ImageOptions)
ImagesToPdfForm = _form(opt.ImagesToPdfOptions)
PdfMergeForm = _form(opt.PdfMergeOptions)
PdfSplitForm = _form(opt.PdfSplitOptions)
PdfExtractForm = _form(opt.PdfExtractOptions)
PdfToImagesForm = _form(opt.PdfToImagesOptions)
PdfCompressForm = _form(opt.PdfCompressOptions)
PdfToTextForm = _form(opt.PdfToTextOptions)
NoOptionsForm = _form(opt.NoOptions)
TxtToPdfForm = _form(opt.TxtToPdfOptions)
CsvToXlsxForm = _form(opt.CsvToXlsxOptions)
XlsxToCsvForm = _form(opt.XlsxToCsvOptions)
JsonToCsvForm = _form(opt.JsonToCsvOptions)
CsvToJsonForm = _form(opt.CsvToJsonOptions)
JsonFormatForm = _form(opt.JsonFormatOptions)

ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    413: {"model": ErrorResponse, "description": "Upload too large"},
    415: {"model": ErrorResponse, "description": "File type not accepted"},
    422: {"model": ErrorResponse, "description": "Invalid options or unreadable/corrupt file"},
    429: {"model": ErrorResponse, "description": "Rate limited"},
    503: {"model": ErrorResponse, "description": "Server busy or a required tool is not installed"},
    504: {"model": ErrorResponse, "description": "Conversion timed out"},
}
