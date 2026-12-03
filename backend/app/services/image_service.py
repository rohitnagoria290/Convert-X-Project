"""Image conversion, resizing, compression and image-to-PDF."""

from __future__ import annotations

import io
from pathlib import Path
from typing import NamedTuple

import pymupdf
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.exceptions import InvalidFile, InvalidOption
from app.schemas.options import ImageOptions, ImagesToPdfOptions
from app.services.conversion_service import ConversionContext, ConversionOutput
from app.utils.file_helpers import human_size, safe_filename

IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp"})
_ACCEPTED_FORMATS = {"PNG", "JPEG", "WEBP", "BMP"}
_OUTPUT = {
    "png": ("PNG", ".png", "image/png"),
    "jpg": ("JPEG", ".jpg", "image/jpeg"),
    "webp": ("WEBP", ".webp", "image/webp"),
}
_PAGE_SIZES_PT = {"a4": (595.0, 842.0)}
_FIT_DPI = 150.0
_A4_MARGIN_PT = 36.0


class LoadedImage(NamedTuple):
    image: Image.Image
    frames: int  # frames in the source file; only the first is ever used
    format: str  # Pillow format name of the source: PNG, JPEG, WEBP or BMP


def open_image(path: Path, max_pixels: int) -> LoadedImage:
    """Open, verify and fully decode an image, applying EXIF orientation.

    The pixel budget is checked from the header *before* any decoding happens,
    which is what stops decompression-bomb files.
    """
    try:
        image = Image.open(path)
    except Image.DecompressionBombError as exc:
        raise InvalidFile("This image has too many pixels to process safely.") from exc
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
        raise InvalidFile("This file could not be read as an image. It may be corrupted.") from exc

    if image.format not in _ACCEPTED_FORMATS:
        raise InvalidFile("This file is not a PNG, JPEG, WebP or BMP image.")
    width, height = image.size
    if width * height > max_pixels:
        raise InvalidFile(
            f"This image is {width}×{height} pixels, which is more than the {max_pixels:,}-pixel limit."
        )
    try:
        image.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise InvalidFile("This image is damaged or truncated and could not be decoded.") from exc
    frames = getattr(image, "n_frames", 1)
    return LoadedImage(ImageOps.exif_transpose(image), frames, image.format)


def _has_alpha(image: Image.Image) -> bool:
    return image.mode in ("RGBA", "LA", "PA") or (image.mode == "P" and "transparency" in image.info)


def _hex_to_rgb(value: str) -> tuple[int, int, int]:
    return int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16)


def _flatten(image: Image.Image, background: str) -> Image.Image:
    """Return an opaque RGB image, compositing any transparency over `background`."""
    if _has_alpha(image):
        rgba = image.convert("RGBA")
        canvas = Image.new("RGBA", rgba.size, (*_hex_to_rgb(background), 255))
        canvas.alpha_composite(rgba)
        return canvas.convert("RGB")
    return image.convert("RGB")


def _target_size(size: tuple[int, int], width: int | None, height: int | None, keep_aspect: bool,
                 max_dimension: int, max_pixels: int) -> tuple[int, int]:
    src_w, src_h = size
    if width is None and height is None:
        return size
    if width and height:
        if keep_aspect:
            scale = min(width / src_w, height / src_h)
            new = (max(1, round(src_w * scale)), max(1, round(src_h * scale)))
        else:
            new = (width, height)
    elif width:
        new = (width, max(1, round(src_h * width / src_w)))
    else:
        new = (max(1, round(src_w * height / src_h)), height)  # type: ignore[operator]
    if max(new) > max_dimension or new[0] * new[1] > max_pixels:
        raise InvalidOption(
            f"The requested size {new[0]}×{new[1]} is too large. The maximum is {max_dimension} px per side."
        )
    return new


def convert_image(ctx: ConversionContext, options: ImageOptions) -> ConversionOutput:
    source = ctx.source
    image, frames, source_format = open_image(source.path, ctx.settings.max_image_pixels)
    original_size = image.size
    notes: list[str] = []

    if frames > 1:
        notes.append("This image is animated; only the first frame was converted.")

    target = options.target_format
    if target == "same":
        target = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}.get(source_format, "png")
        if source_format == "BMP":
            notes.append("BMP output is not offered, so the image was saved as PNG (lossless).")

    new_size = _target_size(image.size, options.width, options.height, options.keep_aspect,
                            ctx.settings.max_output_dimension, ctx.settings.max_image_pixels)
    if new_size != image.size:
        image = image.resize(new_size, Image.Resampling.LANCZOS)

    pil_format, ext, media_type = _OUTPUT[target]
    save_args: dict = {}
    if pil_format == "JPEG":
        had_alpha = _has_alpha(image)
        image = _flatten(image, options.background)
        save_args = {"quality": options.quality, "optimize": True}
        if had_alpha:
            notes.append(f"Transparency was replaced with the background colour {options.background}.")
    elif pil_format == "WEBP":
        image = image.convert("RGBA" if _has_alpha(image) else "RGB")
        save_args = {"quality": options.quality, "method": 4}
    else:  # PNG
        if image.mode not in ("RGB", "RGBA", "L", "LA"):
            image = image.convert("RGBA" if _has_alpha(image) else "RGB")
        save_args = {"optimize": True}  # PNG is lossless; the quality setting does not apply

    out_path = ctx.new_output_path(ext)
    try:
        image.save(out_path, format=pil_format, **save_args)
    except (OSError, ValueError) as exc:
        raise InvalidFile("The image could not be written in the selected format.") from exc

    notes.append("Metadata such as EXIF (camera, location) is not copied to the converted image.")
    out_size = out_path.stat().st_size
    return ConversionOutput(
        path=out_path,
        filename=safe_filename(source.original_name, ext),
        media_type=media_type,
        notes=notes,
        stats={
            "width": new_size[0],
            "height": new_size[1],
            "original_width": original_size[0],
            "original_height": original_size[1],
            "input_size": human_size(source.size),
            "output_size": human_size(out_size),
        },
    )


def images_to_pdf(ctx: ConversionContext, options: ImagesToPdfOptions) -> ConversionOutput:
    doc = pymupdf.open()
    try:
        for upload in ctx.inputs:
            image = _flatten(open_image(upload.path, ctx.settings.max_image_pixels).image, "#ffffff")
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=options.quality)

            width_px, height_px = image.size
            if options.page_size == "a4":
                page_w, page_h = _PAGE_SIZES_PT["a4"]
                if width_px > height_px:
                    page_w, page_h = page_h, page_w
                page = doc.new_page(width=page_w, height=page_h)
                avail_w, avail_h = page_w - 2 * _A4_MARGIN_PT, page_h - 2 * _A4_MARGIN_PT
                scale = min(avail_w / width_px, avail_h / height_px)
                w, h = width_px * scale, height_px * scale
                x0, y0 = (page_w - w) / 2, (page_h - h) / 2
                rect = pymupdf.Rect(x0, y0, x0 + w, y0 + h)
            else:
                page = doc.new_page(width=width_px * 72 / _FIT_DPI, height=height_px * 72 / _FIT_DPI)
                rect = page.rect
            page.insert_image(rect, stream=buffer.getvalue())

        out_path = ctx.new_output_path(".pdf")
        doc.save(out_path, garbage=3, deflate=True)
        page_count = doc.page_count
    finally:
        doc.close()

    first = ctx.inputs[0].original_name
    return ConversionOutput(
        path=out_path,
        filename=safe_filename(first, ".pdf", "" if len(ctx.inputs) == 1 else "-images"),
        media_type="application/pdf",
        notes=[
            f"Images are embedded as JPEG at quality {options.quality} (lossy). "
            "Transparent areas become white. Images appear in the order they were added."
        ],
        stats={"pages": page_count, "output_size": human_size(out_path.stat().st_size)},
    )
