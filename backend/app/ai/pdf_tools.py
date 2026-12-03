"""Small deterministic PDF / document operations used by prompts and workflows."""

from __future__ import annotations

import io
import zipfile

import pymupdf
from PIL import Image

from app.core.exceptions import InvalidFile
from app.services import pdf_service
from app.services.conversion_service import ConversionContext, ConversionOutput
from app.utils.file_helpers import human_size, safe_filename

INK_THRESHOLD = 0.002  # fraction of dark pixels below which a rendered page counts as blank


def _is_blank(page: "pymupdf.Page") -> bool:
    if page.get_text("text").strip() or page.get_drawings():
        return False
    # No text and no vector drawings: it may still be a scan, so judge by the ink in the rendered page.
    pix = page.get_pixmap(dpi=40, colorspace=pymupdf.csGRAY)
    samples = pix.samples
    dark = sum(1 for b in samples if b < 200)
    return dark / max(len(samples), 1) < INK_THRESHOLD


def remove_blank_pages(ctx: ConversionContext) -> ConversionOutput:
    src = ctx.source
    doc = pdf_service.open_pymupdf(src.path, ctx.settings.max_pdf_pages)
    out = ctx.new_output_path(".pdf")
    try:
        blank = [i for i, page in enumerate(doc) if _is_blank(page)]
        if len(blank) == doc.page_count:
            raise InvalidFile("Every page of this PDF looks blank, so there is nothing to keep.")
        keep = [i for i in range(doc.page_count) if i not in set(blank)]
        doc.select(keep)
        doc.save(out, garbage=3, deflate=True)
    finally:
        doc.close()
    notes = [f"Removed {len(blank)} blank page(s): {', '.join(str(i + 1) for i in blank)}."] if blank else \
            ["No blank pages were found; the document is unchanged."]
    notes.append("A page counts as blank if it has no text, no vector drawings and almost no visible ink when rendered.")
    return ConversionOutput(path=out, filename=safe_filename(src.original_name, ".pdf", "-no-blank"),
                            media_type="application/pdf", notes=notes,
                            stats={"removed_pages": len(blank), "remaining_pages": len(keep)})


def strip_metadata(ctx: ConversionContext) -> ConversionOutput:
    src = ctx.source
    out = ctx.new_output_path(src.ext)
    removed: list[str] = []
    if src.ext == ".pdf":
        doc = pdf_service.open_pymupdf(src.path, ctx.settings.max_pdf_pages)
        try:
            removed = [k for k, v in (doc.metadata or {}).items() if v]
            doc.set_metadata({})
            doc.del_xml_metadata()
            doc.save(out, garbage=4, clean=True, deflate=True)
        finally:
            doc.close()
        media = "application/pdf"
    elif src.ext == ".docx":
        import docx

        document = docx.Document(str(src.path))
        props = document.core_properties
        for attr in ("author", "last_modified_by", "title", "subject", "keywords", "comments", "category"):
            if getattr(props, attr, ""):
                removed.append(attr)
                setattr(props, attr, "")
        document.save(str(out))
        media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif src.ext in (".jpg", ".jpeg", ".png", ".webp"):
        with Image.open(src.path) as image:
            image.load()
            if image.info.get("exif") or image.getexif():
                removed.append("EXIF")
            clean = Image.new(image.mode, image.size)
            clean.putdata(list(image.getdata()))
            fmt = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}[src.ext]
            clean.save(out, fmt)
        media = f"image/{'jpeg' if src.ext in ('.jpg', '.jpeg') else src.ext[1:]}"
    else:
        raise InvalidFile("Metadata cleaning supports PDF, DOCX and common image files.")
    return ConversionOutput(
        path=out, filename=safe_filename(src.original_name, src.ext, "-clean"), media_type=media,
        notes=[("Removed: " + ", ".join(removed) + ".") if removed else "The file had no metadata to remove.",
               "The original file is unchanged; this is a new copy."],
        stats={"fields_removed": len(removed), "output_size": human_size(out.stat().st_size)})


def extract_tables(ctx: ConversionContext) -> ConversionOutput:
    """Best-effort table extraction from the text layer of a PDF into an Excel workbook."""
    import openpyxl
    from openpyxl.cell.cell import Cell

    src = ctx.source
    doc = pdf_service.open_pymupdf(src.path, ctx.settings.max_pdf_pages)
    book = openpyxl.Workbook(write_only=True)
    count = 0
    try:
        for number, page in enumerate(doc, 1):
            try:
                tables = page.find_tables().tables
            except Exception:
                continue
            for t_index, table in enumerate(tables, 1):
                rows = table.extract()
                if not rows or len(rows) < 2:
                    continue
                count += 1
                sheet = book.create_sheet(f"p{number}-t{t_index}"[:31])
                for row in rows:
                    cells = []
                    for value in row:
                        cell = Cell(sheet, value="" if value is None else str(value))
                        cell.data_type = "s"  # text only: never create formulas from document text
                        cells.append(cell)
                    sheet.append(cells)
    finally:
        doc.close()
    if not count:
        raise InvalidFile("No tables were detected. This works on PDFs with a text layer; for scans run OCR first. "
                          "Tables without clear rows and columns may not be detected.")
    out = ctx.new_output_path(".xlsx")
    book.save(out)
    return ConversionOutput(
        path=out, filename=safe_filename(src.original_name, ".xlsx", "-tables"),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        notes=["Table detection is best effort; check merged cells and multi-line cells against the original."],
        stats={"tables_found": count})
