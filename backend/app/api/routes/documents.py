from fastapi import APIRouter, Depends, UploadFile

from app.api.deps import ERROR_RESPONSES, Conversions, NoOptionsForm, PdfToTextForm, TxtToPdfForm
from app.core.security import rate_limit
from app.schemas.conversion import ConversionResult
from app.services import document_service, pdf_service

router = APIRouter(prefix="/convert", tags=["documents"], dependencies=[Depends(rate_limit)],
                   responses=ERROR_RESPONSES)


@router.post("/txt-to-pdf", response_model=ConversionResult)
async def txt_to_pdf(file: UploadFile, options: TxtToPdfForm, conversions: Conversions) -> ConversionResult:
    """UTF-8 text to a paginated PDF."""
    return await conversions.convert(
        "txt-to-pdf", [file], document_service.TXT_EXTENSIONS, lambda ctx: document_service.txt_to_pdf(ctx, options),
    )


@router.post("/docx-to-pdf", response_model=ConversionResult)
async def docx_to_pdf(file: UploadFile, options: NoOptionsForm, conversions: Conversions) -> ConversionResult:
    """DOCX to PDF through LibreOffice. Returns 503 if LibreOffice is not installed on the server."""
    return await conversions.convert(
        "docx-to-pdf", [file], document_service.DOCX_EXTENSIONS,
        lambda ctx: document_service.docx_to_pdf(ctx, options),
    )


@router.post("/pdf-to-text", response_model=ConversionResult)
async def pdf_to_text(file: UploadFile, options: PdfToTextForm, conversions: Conversions) -> ConversionResult:
    """Extract the text layer of a PDF (no OCR)."""
    return await conversions.convert(
        "pdf-to-text", [file], pdf_service.PDF_EXTENSIONS, lambda ctx: pdf_service.pdf_to_text(ctx, options),
    )


@router.post("/pdf-to-docx", response_model=ConversionResult)
async def pdf_to_docx(file: UploadFile, options: NoOptionsForm, conversions: Conversions) -> ConversionResult:
    """Best-effort, text-only PDF to DOCX. Layout is not preserved."""
    return await conversions.convert(
        "pdf-to-word", [file], pdf_service.PDF_EXTENSIONS, lambda ctx: pdf_service.pdf_to_docx(ctx),
    )
