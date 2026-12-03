from fastapi import APIRouter, Depends, UploadFile

from app.api.deps import ERROR_RESPONSES, Conversions, ImageForm, ImagesToPdfForm
from app.core.security import rate_limit
from app.schemas.conversion import ConversionResult
from app.services import image_service

router = APIRouter(prefix="/convert", tags=["images"], dependencies=[Depends(rate_limit)],
                   responses=ERROR_RESPONSES)


@router.post("/image", response_model=ConversionResult)
async def convert_image(file: UploadFile, options: ImageForm, conversions: Conversions) -> ConversionResult:
    """Convert, resize and/or compress one image (PNG, JPG, WebP, BMP)."""
    return await conversions.convert(
        "image", [file], image_service.IMAGE_EXTENSIONS,
        lambda ctx: image_service.convert_image(ctx, options),
    )


@router.post("/image-to-pdf", response_model=ConversionResult)
async def image_to_pdf(files: list[UploadFile], options: ImagesToPdfForm, conversions: Conversions) -> ConversionResult:
    """Combine one or more images into a PDF (one per page, in upload order)."""
    return await conversions.convert(
        "image-to-pdf", files, image_service.IMAGE_EXTENSIONS,
        lambda ctx: image_service.images_to_pdf(ctx, options),
        min_files=1, max_files=20,
    )
