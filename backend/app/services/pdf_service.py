"""PDF tools: merge, split, extract pages, inspect, render to images, compress, text and DOCX export.

pypdf handles structural operations (merge/split/extract/metadata); PyMuPDF handles
rendering, text extraction and compression.
"""

from __future__ import annotations

import re
import shutil
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import pymupdf
from pypdf import PdfReader, PdfWriter

from app.core.exceptions import (
    ConvertXError,
    EncryptedPdf,
    InvalidFile,
    InvalidOption,
    OutputTooLarge,
)
from app.schemas.conversion import PdfInfo
from app.schemas.options import (
    PdfCompressOptions,
    PdfExtractOptions,
    PdfMergeOptions,
    PdfSplitOptions,
    PdfToImagesOptions,
    PdfToTextOptions,
)
from app.services.conversion_service import ConversionContext, ConversionOutput
from app.utils.archive import ZipBuilder
from app.utils.file_helpers import human_size, safe_filename, safe_stem

PDF_EXTENSIONS = frozenset({".pdf"})
_MAX_RANGE_TOKENS = 100
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_PAGE_NAMES = {"A3": (842, 1191), "A4": (595, 842), "A5": (420, 595), "Letter": (612, 792), "Legal": (612, 1008)}

_COMPRESSION = {  # level -> (dpi_threshold, dpi_target, jpeg_quality)
    "balanced": (170, 150, 75),
    "strong": (120, 96, 55),
}


@contextmanager
def _damaged(message: str = "This PDF is damaged and could not be processed.") -> Iterator[None]:
    """Turn any unexpected parser failure on untrusted input into a clean 422."""
    try:
        yield
    except ConvertXError:
        raise
    except Exception:
        raise InvalidFile(message) from None


# -- opening and validating ---------------------------------------------------------------------
def read_pdf(path: Path, max_pages: int) -> PdfReader:
    """Open with pypdf; reject encrypted, empty, corrupt or oversized documents."""
    with _damaged("This file could not be read as a PDF. It may be corrupted."):
        reader = PdfReader(path, strict=False)
        encrypted = reader.is_encrypted
        count = 0 if encrypted else len(reader.pages)
    if encrypted:
        raise EncryptedPdf("This PDF is password-protected. Remove the password first, then try again.")
    if count == 0:
        raise InvalidFile("This PDF has no pages.")
    if count > max_pages:
        raise InvalidFile(f"This PDF has {count} pages; the limit is {max_pages}.")
    return reader


def open_pymupdf(path: Path, max_pages: int) -> pymupdf.Document:
    with _damaged("This file could not be read as a PDF. It may be corrupted."):
        doc = pymupdf.open(path, filetype="pdf")
    try:
        if doc.needs_pass or doc.is_encrypted:
            raise EncryptedPdf("This PDF is password-protected. Remove the password first, then try again.")
        if doc.page_count == 0:
            raise InvalidFile("This PDF has no pages.")
        if doc.page_count > max_pages:
            raise InvalidFile(f"This PDF has {doc.page_count} pages; the limit is {max_pages}.")
    except BaseException:
        doc.close()
        raise
    return doc


def parse_page_ranges(spec: str, page_count: int) -> list[list[int]]:
    """Parse '1-3,5,7-' into zero-based page lists, one list per comma-separated token.

    Accepted tokens: 'N', 'N-M', 'N-' (to the last page) and the word 'all'.
    """
    text = spec.strip().lower()
    if not text:
        raise InvalidOption("Enter the pages you want, for example 1-3, 5, 8-.")
    if text == "all":
        return [list(range(page_count))]
    tokens = [t.strip() for t in text.split(",")]
    if len(tokens) > _MAX_RANGE_TOKENS:
        raise InvalidOption(f"Too many ranges (limit {_MAX_RANGE_TOKENS}).")
    result: list[list[int]] = []
    for token in tokens:
        match = re.fullmatch(r"(\d+)(?:\s*(-)\s*(\d*))?", token)
        if not match:
            raise InvalidOption(f"'{token}' is not a valid page range. Use forms like 3, 2-5 or 7-.")
        start = int(match.group(1))
        if match.group(2):
            end = int(match.group(3)) if match.group(3) else page_count
        else:
            end = start
        if start < 1 or end < 1 or start > page_count or end > page_count:
            raise InvalidOption(f"'{token}' is outside this document, which has {page_count} page(s).")
        if end < start:
            raise InvalidOption(f"'{token}' goes backwards. Write the lower page number first.")
        result.append(list(range(start - 1, end)))
    return result


def _write_pages(reader: PdfReader, pages: list[int], path: Path) -> None:
    writer = PdfWriter()
    with _damaged():
        for index in pages:
            writer.add_page(reader.pages[index])
        with path.open("wb") as handle:
            writer.write(handle)


def _label(pages: list[int]) -> str:
    return f"{pages[0] + 1}" if len(pages) == 1 else f"{pages[0] + 1}-{pages[-1] + 1}"


# -- operations -----------------------------------------------------------------------------------
def merge_pdfs(ctx: ConversionContext, options: PdfMergeOptions) -> ConversionOutput:
    writer = PdfWriter()
    total = 0
    for upload in ctx.inputs:
        reader = read_pdf(upload.path, ctx.settings.max_pdf_pages)
        total += len(reader.pages)
        if total > ctx.settings.max_pdf_pages:
            raise InvalidFile(f"The merged document would have more than {ctx.settings.max_pdf_pages} pages.")
        with _damaged(f"'{safe_stem(upload.original_name)}' could not be merged. It may be damaged."):
            for page in reader.pages:
                writer.add_page(page)
    out = ctx.new_output_path(".pdf")
    with _damaged(), out.open("wb") as handle:
        writer.write(handle)
    return ConversionOutput(
        path=out, filename="merged.pdf", media_type="application/pdf",
        stats={"files": len(ctx.inputs), "pages": total, "output_size": human_size(out.stat().st_size)},
    )


def split_pdf(ctx: ConversionContext, options: PdfSplitOptions) -> ConversionOutput:
    source = ctx.source
    reader = read_pdf(source.path, ctx.settings.max_pdf_pages)
    count = len(reader.pages)
    groups = ([[i] for i in range(count)] if options.mode == "each_page"
              else parse_page_ranges(options.ranges, count))
    base = safe_stem(source.original_name)

    if len(groups) == 1:
        out = ctx.new_output_path(".pdf")
        _write_pages(reader, groups[0], out)
        return ConversionOutput(
            path=out, filename=f"{base}-pages-{_label(groups[0])}.pdf", media_type="application/pdf",
            stats={"pages": len(groups[0])},
            notes=["Only one range was given, so the result is a single PDF rather than a ZIP."],
        )

    out = ctx.new_output_path(".zip")
    with ZipBuilder(out, ctx.settings.max_decompressed_bytes) as archive:
        for number, pages in enumerate(groups, start=1):
            part = ctx.new_output_path(".pdf")
            _write_pages(reader, pages, part)
            archive.add_file(f"{base}-part-{number:02d}-pages-{_label(pages)}.pdf", part)
            part.unlink()
    return ConversionOutput(
        path=out, filename=f"{base}-split.zip", media_type="application/zip",
        stats={"files": len(groups), "source_pages": count},
    )


def extract_pages(ctx: ConversionContext, options: PdfExtractOptions) -> ConversionOutput:
    source = ctx.source
    reader = read_pdf(source.path, ctx.settings.max_pdf_pages)
    selected = [index for group in parse_page_ranges(options.pages, len(reader.pages)) for index in group]
    out = ctx.new_output_path(".pdf")
    _write_pages(reader, selected, out)
    return ConversionOutput(
        path=out, filename=safe_filename(source.original_name, ".pdf", "-extracted"),
        media_type="application/pdf",
        stats={"pages": len(selected), "source_pages": len(reader.pages)},
    )


def _page_size_name(width: float, height: float) -> str | None:
    for name, (w, h) in _PAGE_NAMES.items():
        for a, b in ((width, height), (height, width)):
            if abs(a - w) <= 3 and abs(b - h) <= 3:
                return name + (" (landscape)" if width > height else "")
    return None


def inspect_pdf(ctx: ConversionContext) -> PdfInfo:
    source = ctx.source
    with _damaged("This file could not be read as a PDF. It may be corrupted."):
        reader = PdfReader(source.path, strict=False)
        encrypted = reader.is_encrypted
    if encrypted:
        return PdfInfo(
            file_size=source.size, encrypted=True,
            notes=["This PDF is password-protected, so its contents and metadata cannot be read."],
        )

    info = PdfInfo(file_size=source.size, encrypted=False)
    with _damaged("This file could not be read as a PDF. It may be corrupted."):
        info.page_count = len(reader.pages)
        info.pdf_version = (reader.pdf_header or "").replace("%PDF-", "") or None
        first = reader.pages[0]
        width, height = float(first.mediabox.width), float(first.mediabox.height)
        info.page_size_points = (round(width, 1), round(height, 1))
        info.page_size_name = _page_size_name(width, height)

    meta = reader.metadata
    if meta is not None:
        for field in ("title", "author", "subject", "creator", "producer"):
            value = getattr(meta, field, None)
            setattr(info, field, str(value) if value else None)
        for field, attr in (("created", "creation_date"), ("modified", "modification_date")):
            try:
                value = getattr(meta, attr, None)
                setattr(info, field, value.isoformat() if value else None)
            except Exception:  # malformed date strings are common; skip rather than fail
                pass

    try:
        doc = open_pymupdf(source.path, ctx.settings.max_pdf_pages)
    except InvalidFile:
        return info
    try:
        sample = min(doc.page_count, 5)
        info.has_text_layer = any(doc[i].get_text().strip() for i in range(sample))
        if not info.has_text_layer:
            info.notes.append(
                "No text found on the first pages. If this is a scan, PDF to text will not work (no OCR)."
            )
    finally:
        doc.close()
    return info


def pdf_to_images(ctx: ConversionContext, options: PdfToImagesOptions) -> ConversionOutput:
    source = ctx.source
    doc = open_pymupdf(source.path, ctx.settings.max_pdf_pages)
    base = safe_stem(source.original_name)
    ext = ".png" if options.format == "png" else ".jpg"
    try:
        groups = parse_page_ranges(options.pages, doc.page_count)
        pages = [index for group in groups for index in group]
        scale = options.dpi / 72
        for index in pages:
            rect = doc[index].rect
            if (rect.width * scale) * (rect.height * scale) > ctx.settings.max_image_pixels:
                raise InvalidOption(
                    f"Page {index + 1} is too large to render at {options.dpi} DPI. Lower the DPI and try again."
                )

        def render(index: int) -> bytes:
            with _damaged(f"Page {index + 1} could not be rendered."):
                pix = doc[index].get_pixmap(dpi=options.dpi, alpha=False)
                return pix.tobytes("png") if options.format == "png" else pix.tobytes("jpg", jpg_quality=90)

        if len(pages) == 1:
            data = render(pages[0])
            out = ctx.new_output_path(ext)
            out.write_bytes(data)
            media = "image/png" if options.format == "png" else "image/jpeg"
            return ConversionOutput(
                path=out, filename=f"{base}-page-{pages[0] + 1}{ext}", media_type=media,
                stats={"pages": 1, "dpi": options.dpi, "output_size": human_size(len(data))},
            )

        out = ctx.new_output_path(".zip")
        digits = len(str(max(pages) + 1))
        with ZipBuilder(out, ctx.settings.max_decompressed_bytes) as archive:
            for index in pages:
                archive.add_bytes(f"{base}-page-{index + 1:0{digits}d}{ext}", render(index))
    finally:
        doc.close()
    notes = ["JPEG output is lossy."] if options.format == "jpg" else []
    return ConversionOutput(
        path=out, filename=f"{base}-images.zip", media_type="application/zip", notes=notes,
        stats={"pages": len(pages), "dpi": options.dpi, "output_size": human_size(out.stat().st_size)},
    )


def compress_pdf(ctx: ConversionContext, options: PdfCompressOptions) -> ConversionOutput:
    source = ctx.source
    doc = open_pymupdf(source.path, ctx.settings.max_pdf_pages)
    out = ctx.new_output_path(".pdf")
    try:
        with _damaged("This PDF could not be compressed. It may be damaged."):
            if options.level != "lossless":
                threshold, target, quality = _COMPRESSION[options.level]
                doc.rewrite_images(dpi_threshold=threshold, dpi_target=target, quality=quality)
            doc.save(out, garbage=4, clean=True, deflate=True, deflate_images=True, deflate_fonts=True)
    finally:
        doc.close()

    before, after = source.size, out.stat().st_size
    notes: list[str] = []
    if options.level != "lossless":
        notes.append("Images were recompressed at reduced quality, and high-resolution images were also "
                     "downsampled (lossy). Text and vector graphics are unchanged.")
    if after >= before:
        shutil.copyfile(source.path, out)
        after = before
        notes.append("This PDF is already well optimised, so no smaller version could be made. "
                     "The original file is returned unchanged.")
    return ConversionOutput(
        path=out, filename=safe_filename(source.original_name, ".pdf", "-compressed"),
        media_type="application/pdf", notes=notes,
        stats={
            "original_size": human_size(before),
            "output_size": human_size(after),
            "reduction_percent": round((1 - after / before) * 100, 1),
        },
    )


_NO_TEXT_MESSAGE = (
    "No text could be found in this PDF. It looks like a scan or image-only document, and this tool "
    "does not include OCR."
)


def pdf_to_text(ctx: ConversionContext, options: PdfToTextOptions) -> ConversionOutput:
    source = ctx.source
    doc = open_pymupdf(source.path, ctx.settings.max_pdf_pages)
    try:
        page_texts: list[str] = []
        for index in range(doc.page_count):
            with _damaged(f"Text on page {index + 1} could not be read."):
                page_texts.append(doc[index].get_text("text"))
    finally:
        doc.close()

    if not any(text.strip() for text in page_texts):
        raise InvalidFile(_NO_TEXT_MESSAGE)

    if options.page_markers:
        combined = "\n".join(f"--- Page {i} ---\n{text}" for i, text in enumerate(page_texts, start=1))
    else:
        combined = "\n".join(page_texts)
    undecodable = combined.count("\x00")
    combined = combined.replace("\x00", "�")

    out = ctx.new_output_path(".txt")
    out.write_text(combined, encoding="utf-8")
    notes = ["Text order and spacing follow the PDF's internal layout and may differ from what you see on screen."]
    if undecodable:
        notes.append(f"{undecodable} character(s) could not be decoded and were replaced with the � symbol.")
    return ConversionOutput(
        path=out, filename=safe_filename(source.original_name, ".txt"), media_type="text/plain; charset=utf-8",
        notes=notes, stats={"pages": len(page_texts), "characters": len(combined)},
    )


def pdf_to_docx(ctx: ConversionContext) -> ConversionOutput:
    """Best-effort: text only, one paragraph per text block. Layout, images and tables are not preserved."""
    from docx import Document

    source = ctx.source
    doc = open_pymupdf(source.path, ctx.settings.max_pdf_pages)
    word = Document()
    images = 0
    paragraphs = 0
    page_count = doc.page_count
    try:
        for index in range(page_count):
            with _damaged(f"Page {index + 1} could not be read."):
                blocks = doc[index].get_text("blocks", sort=True)
            if index:
                word.add_page_break()
            for block in blocks:
                if block[6] == 1:  # image block
                    images += 1
                    continue
                text = " ".join(_CONTROL_CHARS.sub("", block[4]).split())
                if text:
                    word.add_paragraph(text)
                    paragraphs += 1
    finally:
        doc.close()

    if paragraphs == 0:
        raise InvalidFile(_NO_TEXT_MESSAGE)
    out = ctx.new_output_path(".docx")
    word.save(out)
    notes = ["Best-effort, text-only conversion: fonts, columns, tables, headers and formatting are not preserved."]
    if images:
        notes.append(f"{images} image(s) in the PDF were not included.")
    return ConversionOutput(
        path=out, filename=safe_filename(source.original_name, ".docx"),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        notes=notes, stats={"pages": page_count, "paragraphs": paragraphs},
    )
