"""Document conversions: TXT to PDF and DOCX to PDF (LibreOffice)."""

from __future__ import annotations

import html
import io
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

import pymupdf

from app.config import Settings
from app.core.exceptions import (
    ConversionFailed,
    ConversionTimeout,
    InvalidFile,
    ToolUnavailable,
)
from app.core.validation import check_zip_container
from app.schemas.options import NoOptions, TxtToPdfOptions
from app.services.conversion_service import ConversionContext, ConversionOutput
from app.utils.file_helpers import human_size, safe_filename
from app.utils.text import decode_utf8

TXT_EXTENSIONS = frozenset({".txt"})
DOCX_EXTENSIONS = frozenset({".docx"})
MAX_TEXT_CHARS = 2_000_000
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0e-\x1f\x7f]")

_LIBREOFFICE_CANDIDATES = (
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
)
LIBREOFFICE_HELP = "DOCX to PDF needs LibreOffice installed on the server (see the README)."


def find_libreoffice(settings: Settings) -> str | None:
    if settings.libreoffice_path:
        path = Path(settings.libreoffice_path)
        return str(path) if path.is_file() else None
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    return next((c for c in _LIBREOFFICE_CANDIDATES if Path(c).is_file()), None)


def txt_to_pdf(ctx: ConversionContext, options: TxtToPdfOptions) -> ConversionOutput:
    source = ctx.source
    text = decode_utf8(source.path.read_bytes(), "text file")
    if len(text) > MAX_TEXT_CHARS:
        raise InvalidFile(f"This text file is too long for conversion (limit {MAX_TEXT_CHARS:,} characters).")
    text = _CONTROL_CHARS.sub("", text).replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise InvalidFile("This text file contains no text.")

    body = (
        f"<pre style=\"white-space: pre-wrap; font-size: {options.font_size}pt; line-height: 1.25;\">"
        f"{html.escape(text)}</pre>"
    )
    paper = pymupdf.paper_rect(options.page_size)
    content = paper + (54, 54, -54, -54)  # 0.75 inch margins
    buffer = io.BytesIO()
    writer = pymupdf.DocumentWriter(buffer)
    story = pymupdf.Story(html=body)
    pages = 0
    more = True
    while more:
        pages += 1
        if pages > ctx.settings.max_pdf_pages * 4:
            raise InvalidFile("This text would produce too many pages to convert safely.")
        device = writer.begin_page(paper)
        more, _ = story.place(content)
        story.draw(device)
        writer.end_page()
    writer.close()

    out = ctx.new_output_path(".pdf")
    out.write_bytes(buffer.getvalue())

    notes: list[str] = []
    with pymupdf.open(out) as check:
        missing = sum(page.get_text().count("\x00") for page in check)
    if missing:
        notes.append(
            f"{missing} character(s), such as emoji, are not available in the built-in fonts and appear "
            "blank in the PDF."
        )
    return ConversionOutput(
        path=out, filename=safe_filename(source.original_name, ".pdf"), media_type="application/pdf",
        notes=notes, stats={"pages": pages, "output_size": human_size(out.stat().st_size)},
    )


def _terminate(process: subprocess.Popen) -> None:
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True, check=False)
        else:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        process.kill()


def docx_to_pdf(ctx: ConversionContext, options: NoOptions) -> ConversionOutput:
    soffice = find_libreoffice(ctx.settings)
    if soffice is None:
        raise ToolUnavailable(LIBREOFFICE_HELP)

    source = ctx.source
    check_zip_container(source.path, ctx.settings.max_decompressed_bytes, "DOCX")
    try:
        from docx import Document

        Document(str(source.path))  # real parse: rejects files that are zips but not Word documents
    except Exception:
        raise InvalidFile("This is not a valid DOCX document. It may be corrupted.") from None

    profile = Path(tempfile.mkdtemp(prefix="lo-profile-", dir=ctx.out_dir.parent))
    command = [
        soffice,
        f"-env:UserInstallation={profile.as_uri()}",
        "--headless", "--norestore", "--nolockcheck", "--nodefault", "--nofirststartwizard",
        "--convert-to", "pdf:writer_pdf_Export",
        "--outdir", str(ctx.out_dir),
        str(source.path),
    ]
    popen_kwargs: dict = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "stdin": subprocess.DEVNULL,
                          "cwd": str(profile)}
    if sys.platform == "win32":
        popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        popen_kwargs["start_new_session"] = True

    timeout = max(5, ctx.settings.conversion_timeout_seconds - 5)
    try:
        process = subprocess.Popen(command, **popen_kwargs)  # noqa: S603 - fixed argv, no shell
        try:
            process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            _terminate(process)
            process.communicate()
            raise ConversionTimeout(
                "LibreOffice took too long to convert this document. Try a smaller or simpler file."
            ) from None
    except FileNotFoundError:
        raise ToolUnavailable(LIBREOFFICE_HELP) from None
    finally:
        shutil.rmtree(profile, ignore_errors=True)

    produced = ctx.out_dir / f"{source.path.stem}.pdf"
    if process.returncode != 0 or not produced.is_file() or produced.stat().st_size == 0:
        raise ConversionFailed("LibreOffice could not convert this document. It may be damaged or unsupported.")
    pages = _verified_page_count(produced)
    return ConversionOutput(
        path=produced, filename=safe_filename(source.original_name, ".pdf"), media_type="application/pdf",
        notes=["Converted with LibreOffice. Complex layouts or missing fonts may look slightly different from Word."],
        stats={"pages": pages, "output_size": human_size(produced.stat().st_size)},
    )


def _verified_page_count(path: Path) -> int:
    """Confirm the produced file really is a readable PDF before reporting success."""
    try:
        with pymupdf.open(path, filetype="pdf") as doc:
            if doc.page_count < 1:
                raise ValueError("empty")
            return doc.page_count
    except Exception:
        raise ConversionFailed("The converted PDF could not be verified, so it was discarded.") from None
