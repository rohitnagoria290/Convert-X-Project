"""The ONLY operations the natural-language command centre and workflow engine may run.

A model (or the rule-based parser) can only choose from this allowlist and fill in typed, validated parameters.
There is no code execution, no shell, no free-form file path and no SQL anywhere in this module.
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.ai import ocr as ocr_mod
from app.ai import optimizer, pdf_tools, privacy, repair
from app.ai.extract import extract
from app.ai.translate import LANGUAGES, translate_paragraphs
from app.core.exceptions import InvalidFile, InvalidOption, ToolUnavailable
from app.schemas import options as opt
from app.services import data_service, document_service, image_service, pdf_service
from app.services.conversion_service import ConversionContext, ConversionOutput
from app.utils.file_helpers import safe_filename

IMG = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp"})
PAGES_RE = re.compile(r"^[0-9][0-9,\-\s]{0,200}$")


class P(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoParams(P):
    pass


class PdfToTextP(P):
    page_markers: bool = False


class PdfToImagesP(P):
    format: Literal["png", "jpg"] = "png"
    dpi: int = Field(150, ge=72, le=300)
    pages: str = "all"


class CompressP(P):
    target_kb: int | None = Field(None, ge=10, le=500_000)
    level: Literal["lossless", "balanced", "strong"] = "balanced"


class ExtractPagesP(P):
    pages: str = Field(..., min_length=1, max_length=200)

    @field_validator("pages")
    @classmethod
    def _ok(cls, v: str) -> str:
        v = v.strip()
        if not PAGES_RE.match(v):
            raise ValueError("pages may only contain numbers, commas and dashes, e.g. 2,4,7 or 3-5")
        return v


class OcrP(P):
    language: str = Field("eng", max_length=40)
    output: Literal["searchable_pdf", "text", "json"] = "searchable_pdf"


class RedactP(P):
    categories: list[Literal["email", "phone", "aadhaar", "pan", "credit_card", "ifsc", "ssn", "ip_address",
                             "date_of_birth", "address", "passport"]] = Field(..., min_length=1)
    strip_metadata: bool = True


class TranslateP(P):
    target_language: str = Field(..., max_length=20)

    @field_validator("target_language")
    @classmethod
    def _ok(cls, v: str) -> str:
        if v.strip().lower() not in LANGUAGES:
            raise ValueError("unsupported language; choose one of: " + ", ".join(LANGUAGES.values()))
        return v.strip().lower()


class ImageConvertP(P):
    target_format: Literal["png", "jpg", "webp"] = "jpg"
    quality: int = Field(85, ge=1, le=100)
    width: int | None = Field(None, ge=1, le=16000)
    height: int | None = Field(None, ge=1, le=16000)


class CsvToXlsxP(P):
    keep_text: bool = True  # True = keep every value as text, so leading zeros survive


class XlsxToCsvP(P):
    sheet: str = Field("", max_length=100)


class JsonFormatP(P):
    mode: Literal["pretty", "minify"] = "pretty"


class AudioP(P):
    language: str = Field("en", max_length=10)
    voice: str = Field("", max_length=60)


@dataclass
class Env:
    settings: Any
    runtime: Any = None        # AIRuntime, needed by AI steps
    ai_options: Any = None     # AIOptions of this request


@dataclass(frozen=True)
class Action:
    name: str
    label: str
    description: str
    params: type[P]
    inputs: frozenset[str]
    produces: Callable[[P, str], str]
    run: Callable[[Env, ConversionContext, Any], ConversionOutput] | None = None
    run_async: Callable[[Env, ConversionContext, Any], Awaitable[ConversionOutput]] | None = None
    heavy: bool = False
    needs_ai: bool = False
    lossy: bool = False
    requires: str | None = None  # capability name, see availability()


def _same(_: P, ext: str) -> str:
    return ext


def _fixed(ext: str) -> Callable[[P, str], str]:
    return lambda _p, _e: ext


# -- sync handlers (file -> file) -------------------------------------------------------------------
def _compress(env: Env, ctx: ConversionContext, p: CompressP) -> ConversionOutput:
    if p.target_kb:
        return optimizer.compress_to_target(ctx, p.target_kb)
    return pdf_service.compress_pdf(ctx, opt.PdfCompressOptions(level=p.level))


def _csv_to_xlsx(env, ctx, p: CsvToXlsxP):
    return data_service.csv_to_xlsx(ctx, opt.CsvToXlsxOptions(type_handling="text" if p.keep_text else "auto"))


def _image_convert(env, ctx, p: ImageConvertP):
    return image_service.convert_image(ctx, opt.ImageOptions(target_format=p.target_format, quality=p.quality,
                                                             width=p.width, height=p.height))


def _redact(env: Env, ctx: ConversionContext, p: RedactP) -> ConversionOutput:
    src = ctx.source
    s = env.settings
    doc = extract(src.path, src.ext, src.original_name, max_pages=s.max_pdf_pages, max_uncompressed=s.max_decompressed_bytes)
    wanted = set(p.categories)
    values = sorted({f.value for f in privacy.scan(doc) if f.category in wanted}, key=len, reverse=True)
    out = ctx.new_output_path(src.ext)
    if src.ext == ".pdf":
        report = privacy.redact_pdf(src.path, out, values, strip_metadata=p.strip_metadata, max_pages=s.max_pdf_pages)
        media = "application/pdf"
    elif src.ext == ".docx":
        report = privacy.redact_docx(src.path, out, values, strip_metadata=p.strip_metadata)
        media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    else:
        text = src.path.read_text("utf8")
        out.write_text(privacy.redact_text(text, values), "utf8")
        report = privacy.RedactionReport(removed_values=len(values), located=len(values), verified_clean=True)
        report.leftovers = privacy._leftover_count(out.read_text("utf8"), values)
        report.verified_clean = report.leftovers == 0
        media = "text/csv; charset=utf-8" if src.ext == ".csv" else "text/plain; charset=utf-8"
    if not report.verified_clean:
        raise InvalidFile("Redaction could not be verified: some selected values are still present in the output, "
                          "so the file was NOT produced. Try the PDF/DOCX route or remove those values manually.")
    notes = [f"{len(values)} distinct value(s) removed and verified absent from the output file.",
             "Scanned pages (images) cannot be searched for personal data; run OCR first if the document contains scans."]
    if report.not_located:
        notes.append(f"{len(report.not_located)} value(s) were detected in the text but could not be located on the page "
                     "to cover; the verification step shows none remain in the file's text.")
    return ConversionOutput(out, safe_filename(src.original_name, src.ext, "-redacted"), media, notes,
                            {"values_removed": len(values), "verified_clean": True, "metadata_stripped": p.strip_metadata})


def _ocr(env, ctx, p: OcrP):
    out = ocr_mod.ocr(ctx, p.language, p.output)
    return out


# -- async handlers (use a model) ------------------------------------------------------------------
async def _translate(env: Env, ctx: ConversionContext, p: TranslateP) -> ConversionOutput:
    if env.runtime is None:
        raise ToolUnavailable("AI is not available on this server.")
    src = ctx.source
    s = env.settings
    doc = extract(src.path, src.ext, src.original_name, max_pages=s.max_pdf_pages, max_uncompressed=s.max_decompressed_bytes)
    sensitive = privacy.has_sensitive(doc)
    if src.ext == ".docx":
        import docx

        document = docx.Document(str(src.path))
        paras = []

        def collect(container) -> None:
            for para in container.paragraphs:
                paras.append(para)
            for table in container.tables:
                for row in table.rows:
                    for cell in row.cells:
                        collect(cell)

        collect(document)
        texts = [para.text for para in paras]
        translated, report = await translate_paragraphs(env.runtime.router, env.ai_options, texts, p.target_language,
                                                        sensitive=sensitive)
        for para, new, old in zip(paras, translated, texts):
            if new != old and para.runs:
                para.runs[0].text = new          # headings keep their style; run formatting of the first run is kept
                for run in para.runs[1:]:
                    run.text = ""
        out = ctx.new_output_path(".docx")
        document.save(str(out))
        ext, media = ".docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    else:
        lines = src.path.read_text("utf8").split("\n")
        translated, report = await translate_paragraphs(env.runtime.router, env.ai_options, lines, p.target_language,
                                                        sensitive=sensitive)
        out = ctx.new_output_path(".txt")
        out.write_text("\n".join(translated), "utf8")
        ext, media = ".txt", "text/plain; charset=utf-8"
    notes = [report["verified"], report["not_verified"]]
    if report["paragraphs_kept_original"]:
        notes.append(f"{report['paragraphs_kept_original']} paragraph(s) were left in the original language because the "
                     "translation could not keep every number or code unchanged.")
    if report["route"]:
        notes.append(f"Translated by {report['route']['model']} ({report['route']['kind']}).")
    return ConversionOutput(out, safe_filename(src.original_name, ext, f"-{p.target_language}"), media, notes,
                            {"translated": report["paragraphs_translated"], "kept_original": report["paragraphs_kept_original"],
                             "language": report["target_language"]})


def _build() -> dict[str, Action]:
    A = Action
    pdf = frozenset({".pdf"})
    items = [
        A("pdf_to_word", "PDF → Word", "Convert a text PDF to an editable Word document (text only, best effort).", NoParams, pdf,
          _fixed(".docx"), run=lambda e, c, p: pdf_service.pdf_to_docx(c)),
        A("pdf_to_text", "PDF → Text", "Extract the text layer of a PDF.", PdfToTextP, pdf, _fixed(".txt"),
          run=lambda e, c, p: pdf_service.pdf_to_text(c, opt.PdfToTextOptions(page_markers=p.page_markers))),
        A("pdf_to_images", "PDF → Images", "Render PDF pages as images in a ZIP.", PdfToImagesP, pdf, _fixed(".zip"),
          run=lambda e, c, p: pdf_service.pdf_to_images(c, opt.PdfToImagesOptions(format=p.format, dpi=p.dpi, pages=p.pages))),
        A("compress_pdf", "Compress PDF", "Reduce PDF size, optionally to a target size in KB (lossy for images).", CompressP,
          pdf, _same, run=_compress, lossy=True),
        A("extract_pages", "Extract pages", "Keep only the listed pages, e.g. '2,4,7' or '3-5'.", ExtractPagesP, pdf, _same,
          run=lambda e, c, p: pdf_service.extract_pages(c, opt.PdfExtractOptions(pages=p.pages))),
        A("remove_blank_pages", "Remove blank pages", "Delete pages with no text, drawings or visible ink.", NoParams, pdf, _same,
          run=lambda e, c, p: pdf_tools.remove_blank_pages(c)),
        A("ocr", "OCR", "Recognise text in scans and images (Tesseract). Not for handwriting.", OcrP, pdf | IMG,
          lambda p, e: {"searchable_pdf": ".pdf", "text": ".txt", "json": ".json"}[p.output], run=_ocr, heavy=True,
          requires="ocr"),
        A("extract_tables", "Extract tables", "Best-effort table extraction from a PDF text layer into Excel.", NoParams, pdf,
          _fixed(".xlsx"), run=lambda e, c, p: pdf_tools.extract_tables(c)),
        A("redact", "Redact personal data", "Permanently remove selected kinds of personal data (verified).", RedactP,
          pdf | {".docx", ".txt", ".csv"}, _same, run=_redact),
        A("strip_metadata", "Remove metadata", "Remove author, EXIF and other metadata into a new copy.", NoParams,
          pdf | {".docx", ".jpg", ".jpeg", ".png", ".webp"}, _same, run=lambda e, c, p: pdf_tools.strip_metadata(c)),
        A("repair", "Repair file", "Recover content from a damaged PDF, DOCX or XLSX into a new file.", NoParams,
          pdf | {".docx", ".xlsx"}, _same, run=lambda e, c, p: repair.repair(c)),
        A("translate", "Translate", "Translate a Word or text document with numbers and dates protected.", TranslateP,
          frozenset({".docx", ".txt", ".md"}), lambda p, e: ".docx" if e == ".docx" else ".txt", run_async=_translate,
          needs_ai=True, heavy=True),
        A("image_convert", "Convert / resize image", "Change image format, size or quality.", ImageConvertP, IMG,
          lambda p, e: "." + p.target_format, run=_image_convert),
        A("images_to_pdf", "Image → PDF", "Put an image on a PDF page.", NoParams, IMG, _fixed(".pdf"),
          run=lambda e, c, p: image_service.images_to_pdf(c, opt.ImagesToPdfOptions())),
        A("docx_to_pdf", "Word → PDF", "Convert a Word document to PDF (needs LibreOffice).", NoParams, frozenset({".docx"}),
          _fixed(".pdf"), run=lambda e, c, p: document_service.docx_to_pdf(c, opt.NoOptions()), requires="libreoffice"),
        A("txt_to_pdf", "Text → PDF", "Turn a UTF-8 text file into a PDF.", NoParams, frozenset({".txt"}), _fixed(".pdf"),
          run=lambda e, c, p: document_service.txt_to_pdf(c, opt.TxtToPdfOptions())),
        A("csv_to_xlsx", "CSV → Excel", "Convert CSV to Excel; values stay text so leading zeros survive.", CsvToXlsxP,
          frozenset({".csv"}), _fixed(".xlsx"), run=_csv_to_xlsx),
        A("xlsx_to_csv", "Excel → CSV", "Convert an Excel sheet to CSV.", XlsxToCsvP, frozenset({".xlsx"}), _fixed(".csv"),
          run=lambda e, c, p: data_service.xlsx_to_csv(c, opt.XlsxToCsvOptions(sheet=p.sheet))),
        A("csv_to_json", "CSV → JSON", "Convert CSV rows to JSON (values stay text).", NoParams, frozenset({".csv"}), _fixed(".json"),
          run=lambda e, c, p: data_service.csv_to_json(c, opt.CsvToJsonOptions())),
        A("json_to_csv", "JSON → CSV", "Flatten a JSON array of objects into CSV.", NoParams, frozenset({".json"}), _fixed(".csv"),
          run=lambda e, c, p: data_service.json_to_csv(c, opt.JsonToCsvOptions())),
        A("json_format", "Format JSON", "Pretty-print or minify JSON and validate it.", JsonFormatP, frozenset({".json"}), _same,
          run=lambda e, c, p: data_service.format_json(c, opt.JsonFormatOptions(mode=p.mode))),
    ]
    return {a.name: a for a in items}


REGISTRY: dict[str, Action] = _build()
ALL_INPUT_EXTS = frozenset().union(*(a.inputs for a in REGISTRY.values()))


def availability(env_caps: dict, ai_available: bool) -> dict[str, tuple[bool, str]]:
    """Per action: (available, reason if not)."""
    out: dict[str, tuple[bool, str]] = {}
    for name, a in REGISTRY.items():
        if a.requires == "ocr" and not env_caps.get("ocr", {}).get("available"):
            out[name] = (False, "Tesseract OCR is not installed on this server.")
        elif a.requires == "libreoffice" and not env_caps.get("libreoffice"):
            out[name] = (False, "LibreOffice is not installed on this server.")
        elif a.needs_ai and not ai_available:
            out[name] = (False, "No AI model is available (start Ollama or configure a cloud provider).")
        else:
            out[name] = (True, "")
    return out


def schema_for_llm() -> str:
    lines = []
    for name, a in REGISTRY.items():
        fields = ", ".join(f"{k}: {v.annotation}" for k, v in a.params.model_fields.items()) or "no params"
        exts = ",".join(sorted(a.inputs))
        lines.append(f"- {name} ({exts}): {a.description} params: {{{fields}}}")
    return "\n".join(lines)
