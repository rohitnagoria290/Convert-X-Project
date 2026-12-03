from fastapi import APIRouter, Depends, UploadFile

from app.api.deps import (
    ERROR_RESPONSES,
    Conversions,
    PdfCompressForm,
    PdfExtractForm,
    PdfMergeForm,
    PdfSplitForm,
    PdfToImagesForm,
)
from app.core.security import rate_limit
from app.schemas.conversion import ConversionResult, PdfInfo
from app.services import pdf_service

router = APIRouter(prefix="/convert", tags=["pdf"], dependencies=[Depends(rate_limit)], responses=ERROR_RESPONSES)
inspect_router = APIRouter(prefix="/inspect", tags=["pdf"], dependencies=[Depends(rate_limit)],
                           responses=ERROR_RESPONSES)

_PDF = pdf_service.PDF_EXTENSIONS


@router.post("/pdf/merge", response_model=ConversionResult)
async def merge(files: list[UploadFile], options: PdfMergeForm, conversions: Conversions) -> ConversionResult:
    """Merge two or more PDFs, in upload order."""
    return await conversions.convert(
        "pdf-merge", files, _PDF, lambda ctx: pdf_service.merge_pdfs(ctx, options), min_files=2, max_files=20,
    )


@router.post("/pdf/split", response_model=ConversionResult)
async def split(file: UploadFile, options: PdfSplitForm, conversions: Conversions) -> ConversionResult:
    """Split by page ranges (one PDF per range, zipped) or into single pages."""
    return await conversions.convert("pdf-split", [file], _PDF, lambda ctx: pdf_service.split_pdf(ctx, options))


@router.post("/pdf/extract", response_model=ConversionResult)
async def extract(file: UploadFile, options: PdfExtractForm, conversions: Conversions) -> ConversionResult:
    """Keep only the selected pages, in the order given."""
    return await conversions.convert("pdf-extract", [file], _PDF, lambda ctx: pdf_service.extract_pages(ctx, options))


@router.post("/pdf/compress", response_model=ConversionResult)
async def compress(file: UploadFile, options: PdfCompressForm, conversions: Conversions) -> ConversionResult:
    """Lossless clean-up, or lossy image recompression (balanced / strong)."""
    return await conversions.convert("pdf-compress", [file], _PDF, lambda ctx: pdf_service.compress_pdf(ctx, options))


@router.post("/pdf-to-images", response_model=ConversionResult)
async def to_images(file: UploadFile, options: PdfToImagesForm, conversions: Conversions) -> ConversionResult:
    """Render pages to PNG or JPG. One page returns an image; several return a ZIP."""
    return await conversions.convert(
        "pdf-to-images", [file], _PDF, lambda ctx: pdf_service.pdf_to_images(ctx, options),
    )


@inspect_router.post("/pdf", response_model=PdfInfo)
async def info(file: UploadFile, conversions: Conversions) -> PdfInfo:
    """Page count, page size, metadata and whether the PDF has a text layer. Nothing is stored."""
    return await conversions.inspect("pdf-info", file, _PDF, pdf_service.inspect_pdf)
