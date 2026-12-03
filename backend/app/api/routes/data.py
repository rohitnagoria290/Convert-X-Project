from fastapi import APIRouter, Depends, UploadFile

from app.api.deps import (
    ERROR_RESPONSES,
    Conversions,
    CsvToJsonForm,
    CsvToXlsxForm,
    JsonFormatForm,
    JsonToCsvForm,
    XlsxToCsvForm,
)
from app.core.security import rate_limit
from app.schemas.conversion import ConversionResult, WorkbookInfo
from app.services import data_service

router = APIRouter(prefix="/convert", tags=["data"], dependencies=[Depends(rate_limit)], responses=ERROR_RESPONSES)
inspect_router = APIRouter(prefix="/inspect", tags=["data"], dependencies=[Depends(rate_limit)],
                           responses=ERROR_RESPONSES)


@router.post("/csv-to-xlsx", response_model=ConversionResult)
async def csv_to_xlsx(file: UploadFile, options: CsvToXlsxForm, conversions: Conversions) -> ConversionResult:
    return await conversions.convert(
        "csv-to-xlsx", [file], data_service.CSV_EXTENSIONS, lambda ctx: data_service.csv_to_xlsx(ctx, options),
    )


@router.post("/xlsx-to-csv", response_model=ConversionResult)
async def xlsx_to_csv(file: UploadFile, options: XlsxToCsvForm, conversions: Conversions) -> ConversionResult:
    """Export one sheet as CSV, or every sheet as a ZIP (sheet='__all__')."""
    return await conversions.convert(
        "xlsx-to-csv", [file], data_service.XLSX_EXTENSIONS, lambda ctx: data_service.xlsx_to_csv(ctx, options),
    )


@router.post("/json-to-csv", response_model=ConversionResult)
async def json_to_csv(file: UploadFile, options: JsonToCsvForm, conversions: Conversions) -> ConversionResult:
    return await conversions.convert(
        "json-to-csv", [file], data_service.JSON_EXTENSIONS, lambda ctx: data_service.json_to_csv(ctx, options),
    )


@router.post("/csv-to-json", response_model=ConversionResult)
async def csv_to_json(file: UploadFile, options: CsvToJsonForm, conversions: Conversions) -> ConversionResult:
    return await conversions.convert(
        "csv-to-json", [file], data_service.CSV_EXTENSIONS, lambda ctx: data_service.csv_to_json(ctx, options),
    )


@router.post("/json-format", response_model=ConversionResult)
async def json_format(file: UploadFile, options: JsonFormatForm, conversions: Conversions) -> ConversionResult:
    """Validate JSON strictly, then pretty-print or minify it. Accepts .json and .txt files."""
    return await conversions.convert(
        "json-format", [file], data_service.JSON_OR_TEXT_EXTENSIONS,
        lambda ctx: data_service.format_json(ctx, options),
    )


@inspect_router.post("/xlsx", response_model=WorkbookInfo)
async def workbook_sheets(file: UploadFile, conversions: Conversions) -> WorkbookInfo:
    """List the sheets of a workbook so the user can choose one. Nothing is stored."""
    return await conversions.inspect("xlsx-sheets", file, data_service.XLSX_EXTENSIONS, data_service.inspect_xlsx)
