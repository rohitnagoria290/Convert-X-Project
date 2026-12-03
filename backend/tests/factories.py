"""Generators for small test files. Nothing here reads real or private documents."""

from __future__ import annotations

import io
import json

import pymupdf
from docx import Document
from openpyxl import Workbook
from PIL import Image
from pypdf import PdfReader, PdfWriter


def png_bytes(size=(40, 30), color=(200, 30, 30), mode="RGB") -> bytes:
    buf = io.BytesIO()
    Image.new(mode, size, color).save(buf, "PNG")
    return buf.getvalue()


def transparent_png_bytes(size=(20, 20)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", size, (0, 0, 0, 0)).save(buf, "PNG")  # fully transparent
    return buf.getvalue()


def jpeg_bytes(size=(40, 30), color=(30, 120, 200), exif_orientation: int | None = None) -> bytes:
    buf = io.BytesIO()
    image = Image.new("RGB", size, color)
    if exif_orientation:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation
        exif[0x010F] = "SecretCameraMaker"  # something we can check is stripped
        image.save(buf, "JPEG", exif=exif)
    else:
        image.save(buf, "JPEG")
    return buf.getvalue()


def webp_bytes(size=(40, 30)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (10, 200, 10)).save(buf, "WEBP")
    return buf.getvalue()


def bmp_bytes(size=(40, 30)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (10, 10, 200)).save(buf, "BMP")
    return buf.getvalue()


def pdf_bytes(pages: int = 3, text_prefix: str = "Page") -> bytes:
    doc = pymupdf.open()
    for number in range(1, pages + 1):
        page = doc.new_page()
        page.insert_text((72, 100), f"{text_prefix} {number} hello ConvertX", fontsize=14)
    data = doc.tobytes()
    doc.close()
    return data


def scanned_pdf_bytes() -> bytes:
    """A PDF whose only content is an image, so it has no text layer."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(page.rect, stream=png_bytes((200, 280)))
    data = doc.tobytes()
    doc.close()
    return data


def encrypted_pdf_bytes(password: str = "secret") -> bytes:
    writer = PdfWriter()
    for page in PdfReader(io.BytesIO(pdf_bytes(1))).pages:
        writer.add_page(page)
    writer.encrypt(password)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def corrupt_pdf_bytes() -> bytes:
    return b"%PDF-1.4\n1 0 obj\n<< /Broken true >>\nthis is not a real pdf" + b"\x00\x01" * 50


def csv_bytes(rows: list[list[str]], delimiter: str = ",") -> bytes:
    out = io.StringIO()
    import csv

    csv.writer(out, delimiter=delimiter, lineterminator="\n").writerows(rows)
    return out.getvalue().encode("utf-8")


def xlsx_bytes(sheets: dict[str, list[list]] | None = None, text_formulas: bool = False) -> bytes:
    """Build a workbook. By default a string like "=2+2" becomes a real formula (as openpyxl does);
    with text_formulas=True it is stored as literal text instead."""
    sheets = sheets or {"People": [["name", "zip", "age"], ["Asha", "00123", 31], ["Ravi", "40001", 28]]}
    wb = Workbook()
    first = True
    for name, rows in sheets.items():
        ws = wb.active if first else wb.create_sheet()
        ws.title = name
        first = False
        for r, row in enumerate(rows, start=1):
            for c, value in enumerate(row, start=1):
                cell = ws.cell(row=r, column=c, value=value)
                if text_formulas and isinstance(value, str) and value.startswith("="):
                    cell.data_type = "s"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def json_bytes(value) -> bytes:
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def docx_bytes(text: str = "Hello from ConvertX") -> bytes:
    doc = Document()
    doc.add_paragraph(text)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
