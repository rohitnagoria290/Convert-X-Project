"""The catalogue of implemented tools.

A tool is listed here only if its conversion path is implemented and tested. Adding a
new tool means: write the service function, add a route, add an entry below. The
frontend renders cards and forms from this data, so nothing in the UI can point at a
tool that does not exist. `tests/test_tools.py` checks every entry against the real routes.
"""

from __future__ import annotations

from app.config import Settings
from app.schemas.tools import Choice, OptionSpec, ToolSpec
from app.services.document_service import LIBREOFFICE_HELP, find_libreoffice

_IMAGE_EXT = [".png", ".jpg", ".jpeg", ".webp", ".bmp"]


def _choices(*pairs: tuple[str, str]) -> list[Choice]:
    return [Choice(value=value, label=label) for value, label in pairs]


_DELIMITERS = _choices((",", "Comma ( , )"), (";", "Semicolon ( ; )"), ("\t", "Tab"), ("|", "Pipe ( | )"))
_AUTO_DELIMITERS = [Choice(value="auto", label="Detect automatically"), *_DELIMITERS]
_PAGES_HELP = "Use page numbers and ranges separated by commas, e.g. 1-3, 5, 8- (8- means page 8 to the end)."

_TYPE_HANDLING = OptionSpec(
    name="type_handling", label="Values", type="select", default="auto",
    choices=_choices(("auto", "Detect numbers (keeps leading zeros as text)"), ("text", "Keep everything as text")),
    help="Numbers with leading zeros, a '+' sign or more than 15 digits are always kept as text.",
)


def build_tools(settings: Settings) -> list[ToolSpec]:
    libreoffice_ok = find_libreoffice(settings) is not None
    tools = [
        # ---- Images ----
        ToolSpec(
            id="image-convert", name="Image converter",
            description="Convert between PNG, JPG, WebP and BMP, with optional resize and quality control.",
            categories=["image"], from_format="PNG · JPG · WEBP · BMP", to_format="PNG · JPG · WEBP",
            endpoint="/api/convert/image", accept=_IMAGE_EXT, popular=True,
            keywords=["png", "jpg", "jpeg", "webp", "bmp", "photo", "picture"],
            options=[
                OptionSpec(name="target_format", label="Convert to", type="select", default="png", required=True,
                           choices=_choices(("png", "PNG (lossless)"), ("jpg", "JPG"), ("webp", "WebP"))),
                OptionSpec(name="quality", label="Quality", type="number", default=85, min=1, max=100,
                           help="Higher means better quality and a larger file.",
                           visible_when={"target_format": ["jpg", "webp"]}),
                OptionSpec(name="background", label="Background for transparency", type="color", default="#ffffff",
                           help="JPG cannot store transparency, so transparent areas are filled with this colour.",
                           visible_when={"target_format": ["jpg"]}),
                OptionSpec(name="width", label="Width (px)", type="number", min=1, max=16000,
                           placeholder="Keep original", help="Leave both size fields empty to keep the original size."),
                OptionSpec(name="height", label="Height (px)", type="number", min=1, max=16000,
                           placeholder="Keep original"),
                OptionSpec(name="keep_aspect", label="Keep proportions", type="checkbox", default=True),
            ],
        ),
        ToolSpec(
            id="image-resize", name="Resize image",
            description="Change an image's dimensions while keeping its format.",
            categories=["image"], from_format="PNG · JPG · WEBP · BMP", to_format="Same format",
            endpoint="/api/convert/image", accept=_IMAGE_EXT, fixed_values={"target_format": "same"},
            require_one_of=["width", "height"],
            keywords=["resize", "scale", "dimensions", "shrink", "thumbnail"],
            options=[
                OptionSpec(name="width", label="Width (px)", type="number", min=1, max=16000, placeholder="Auto"),
                OptionSpec(name="height", label="Height (px)", type="number", min=1, max=16000, placeholder="Auto"),
                OptionSpec(name="keep_aspect", label="Keep proportions", type="checkbox", default=True,
                           help="If both sizes are set, the image is fitted inside that box."),
            ],
            caution="Enter a width, a height, or both. BMP files are saved as PNG.",
        ),
        ToolSpec(
            id="image-compress", name="Compress image",
            description="Make photos smaller by lowering quality. JPG and WebP shrink the most.",
            categories=["image"], from_format="PNG · JPG · WEBP · BMP", to_format="JPG · WEBP · same",
            endpoint="/api/convert/image", accept=_IMAGE_EXT, badge="lossy",
            keywords=["compress", "optimize", "reduce", "smaller", "size"],
            options=[
                OptionSpec(name="target_format", label="Output format", type="select", default="same", required=True,
                           choices=_choices(("same", "Keep original format"), ("jpg", "JPG"), ("webp", "WebP")),
                           help="PNG stays lossless, so it shrinks only a little. Choose JPG or WebP for big savings."),
                OptionSpec(name="quality", label="Quality", type="number", default=75, min=1, max=100,
                           help="Lower quality gives a smaller file with visible loss at the low end."),
                OptionSpec(name="background", label="Background for transparency", type="color", default="#ffffff",
                           visible_when={"target_format": ["jpg"]}),
            ],
            caution="Lossy: JPG and WebP compression permanently discards some image detail.",
        ),
        ToolSpec(
            id="image-to-pdf", name="Images to PDF",
            description="Combine one or more images into a single PDF, one image per page.",
            categories=["image", "pdf"], from_format="PNG · JPG · WEBP · BMP", to_format="PDF",
            endpoint="/api/convert/image-to-pdf", accept=_IMAGE_EXT, multiple=True, min_files=1, max_files=20,
            popular=True, badge="lossy", keywords=["pdf", "photos", "scan", "combine"],
            options=[
                OptionSpec(name="page_size", label="Page size", type="select", default="fit",
                           choices=_choices(("fit", "Fit to each image"), ("a4", "A4 with margins"))),
                OptionSpec(name="quality", label="Image quality", type="number", default=90, min=40, max=100,
                           help="Images are stored as JPEG inside the PDF."),
            ],
            caution="Images are stored as JPEG inside the PDF (lossy). Transparent areas become white.",
        ),
        # ---- PDF ----
        ToolSpec(
            id="pdf-merge", name="Merge PDFs",
            description="Join several PDFs into one, in the order you list them.",
            categories=["pdf"], from_format="PDF", to_format="PDF",
            endpoint="/api/convert/pdf/merge", accept=[".pdf"], multiple=True, min_files=2, max_files=20,
            popular=True, keywords=["combine", "join", "append"],
        ),
        ToolSpec(
            id="pdf-split", name="Split PDF",
            description="Cut a PDF into separate files by page ranges, or one file per page.",
            categories=["pdf"], from_format="PDF", to_format="PDF · ZIP",
            endpoint="/api/convert/pdf/split", accept=[".pdf"], keywords=["separate", "divide", "cut", "pages"],
            options=[
                OptionSpec(name="mode", label="Split by", type="select", default="ranges", required=True,
                           choices=_choices(("ranges", "Page ranges"), ("each_page", "Every page"))),
                OptionSpec(name="ranges", label="Page ranges", type="text", placeholder="1-3, 4-6, 7-",
                           required=True, visible_when={"mode": ["ranges"]},
                           help="Each comma-separated range becomes its own PDF. Several files are returned as a ZIP."),
            ],
        ),
        ToolSpec(
            id="pdf-extract", name="Extract PDF pages",
            description="Pull selected pages out into a new PDF.",
            categories=["pdf"], from_format="PDF", to_format="PDF",
            endpoint="/api/convert/pdf/extract", accept=[".pdf"], keywords=["select", "pages", "remove", "keep"],
            options=[OptionSpec(name="pages", label="Pages to keep", type="text", placeholder="1, 3-5",
                                required=True, help=_PAGES_HELP)],
        ),
        ToolSpec(
            id="pdf-info", name="PDF info",
            description="See page count, page size, metadata and whether the PDF has selectable text.",
            categories=["pdf"], from_format="PDF", to_format="Details",
            endpoint="/api/inspect/pdf", accept=[".pdf"], output="info",
            keywords=["metadata", "properties", "pages", "inspect", "details"],
        ),
        ToolSpec(
            id="pdf-to-images", name="PDF to images",
            description="Render PDF pages as PNG or JPG images.",
            categories=["pdf"], from_format="PDF", to_format="PNG · JPG",
            endpoint="/api/convert/pdf-to-images", accept=[".pdf"], popular=True,
            keywords=["png", "jpg", "render", "screenshot", "export"],
            options=[
                OptionSpec(name="format", label="Image format", type="select", default="png", required=True,
                           choices=_choices(("png", "PNG (lossless)"), ("jpg", "JPG (lossy)"))),
                OptionSpec(name="dpi", label="Resolution (DPI)", type="number", default=150, min=72, max=300,
                           help="150 suits screens; use 300 for print."),
                OptionSpec(name="pages", label="Pages", type="text", default="all", placeholder="all",
                           help=_PAGES_HELP + " Multiple pages are returned as a ZIP."),
            ],
        ),
        ToolSpec(
            id="pdf-compress", name="Compress PDF",
            description="Reduce a PDF's file size. Lossless clean-up first; stronger levels recompress images.",
            categories=["pdf"], from_format="PDF", to_format="PDF", badge="lossy",
            endpoint="/api/convert/pdf/compress", accept=[".pdf"], keywords=["reduce", "smaller", "optimize", "size"],
            options=[OptionSpec(
                name="level", label="Compression level", type="select", default="lossless", required=True,
                choices=_choices(("lossless", "Lossless (clean-up only)"), ("balanced", "Balanced (lossy images)"),
                                 ("strong", "Strong (lossy images, smaller)")),
            )],
            caution="Balanced and Strong lower image resolution and quality (lossy). Text stays sharp. "
                    "If no smaller file is possible, your original is returned unchanged.",
        ),
        # ---- Documents ----
        ToolSpec(
            id="pdf-to-text", name="PDF to text",
            description="Extract the text from a PDF into a plain .txt file.",
            categories=["document", "pdf"], from_format="PDF", to_format="TXT",
            endpoint="/api/convert/pdf-to-text", accept=[".pdf"], popular=True,
            keywords=["extract", "text", "txt", "copy"],
            options=[OptionSpec(name="page_markers", label="Mark page breaks", type="checkbox", default=False)],
            caution="Works for PDFs with selectable text. Scanned pages need OCR, which is not included.",
        ),
        ToolSpec(
            id="pdf-to-word", name="PDF to Word (text only)",
            description="Best-effort: copies the text of a PDF into an editable .docx.",
            categories=["document", "pdf"], from_format="PDF", to_format="DOCX", badge="best-effort",
            endpoint="/api/convert/pdf-to-docx", accept=[".pdf"], keywords=["word", "docx", "edit", "office"],
            caution="Text only. Layout, columns, tables, images and fonts are not preserved.",
        ),
        ToolSpec(
            id="txt-to-pdf", name="Text to PDF",
            description="Turn a plain text file into a paginated PDF.",
            categories=["document"], from_format="TXT", to_format="PDF",
            endpoint="/api/convert/txt-to-pdf", accept=[".txt"], keywords=["text", "txt", "print"],
            options=[
                OptionSpec(name="page_size", label="Page size", type="select", default="a4",
                           choices=_choices(("a4", "A4"), ("letter", "US Letter"))),
                OptionSpec(name="font_size", label="Font size (pt)", type="number", default=10, min=7, max=18),
            ],
            caution="Files must be UTF-8. Emoji are not supported by the built-in fonts.",
        ),
        ToolSpec(
            id="docx-to-pdf", name="Word to PDF",
            description="Convert a .docx document to PDF using LibreOffice.",
            categories=["document"], from_format="DOCX", to_format="PDF",
            endpoint="/api/convert/docx-to-pdf", accept=[".docx"], popular=True,
            keywords=["word", "docx", "office", "document"],
            available=libreoffice_ok, unavailable_reason=None if libreoffice_ok else LIBREOFFICE_HELP,
            caution="Layout may differ slightly from Word. Password-protected and legacy .doc files are not supported.",
        ),
        # ---- Data ----
        ToolSpec(
            id="csv-to-xlsx", name="CSV to Excel",
            description="Convert a UTF-8 CSV file into an .xlsx workbook.",
            categories=["data"], from_format="CSV", to_format="XLSX",
            endpoint="/api/convert/csv-to-xlsx", accept=[".csv"], popular=True,
            keywords=["excel", "spreadsheet", "xlsx", "csv"],
            options=[
                OptionSpec(name="delimiter", label="Delimiter", type="select", default="auto", choices=_AUTO_DELIMITERS),
                _TYPE_HANDLING,
            ],
        ),
        ToolSpec(
            id="xlsx-to-csv", name="Excel to CSV",
            description="Export a worksheet from an .xlsx workbook as CSV.",
            categories=["data"], from_format="XLSX", to_format="CSV",
            endpoint="/api/convert/xlsx-to-csv", inspect_endpoint="/api/inspect/xlsx", accept=[".xlsx"],
            popular=True, keywords=["excel", "spreadsheet", "sheet", "csv"],
            options=[
                OptionSpec(name="sheet", label="Sheet", type="select", default="", source="xlsx_sheets",
                           help="Choose one sheet, or export every sheet as a ZIP of CSV files."),
                OptionSpec(name="delimiter", label="Delimiter", type="select", default=",", choices=_DELIMITERS),
                OptionSpec(name="utf8_bom", label="Add a UTF-8 BOM (helps Excel show accents correctly)",
                           type="checkbox", default=False),
                OptionSpec(name="escape_formulas", label="Neutralise cells starting with = + - @", type="checkbox",
                           default=False,
                           help="Prefixes such text with an apostrophe so spreadsheet apps cannot run it as a formula. "
                                "This changes those cells."),
            ],
        ),
        ToolSpec(
            id="json-to-csv", name="JSON to CSV",
            description="Turn an array of JSON objects into a CSV table.",
            categories=["data"], from_format="JSON", to_format="CSV",
            endpoint="/api/convert/json-to-csv", accept=[".json"], keywords=["json", "csv", "table", "flatten"],
            options=[
                OptionSpec(name="delimiter", label="Delimiter", type="select", default=",", choices=_DELIMITERS),
                OptionSpec(name="utf8_bom", label="Add a UTF-8 BOM (helps Excel show accents correctly)",
                           type="checkbox", default=False),
                OptionSpec(name="escape_formulas", label="Neutralise cells starting with = + - @", type="checkbox",
                           default=False,
                           help="Prefixes such text with an apostrophe so spreadsheet apps cannot run it as a formula. "
                                "This changes those cells."),
            ],
            caution="Expects an array of objects. Nested objects become dotted columns; arrays are kept as JSON text.",
        ),
        ToolSpec(
            id="csv-to-json", name="CSV to JSON",
            description="Convert a CSV file with a header row into a JSON array of objects.",
            categories=["data"], from_format="CSV", to_format="JSON",
            endpoint="/api/convert/csv-to-json", accept=[".csv"], keywords=["json", "csv", "api", "records"],
            options=[
                OptionSpec(name="delimiter", label="Delimiter", type="select", default="auto", choices=_AUTO_DELIMITERS),
                OptionSpec(name="type_handling", label="Values", type="select", default="text",
                           choices=_choices(("text", "Keep everything as text"),
                                            ("auto", "Detect numbers and true/false")),
                           help="Numbers with leading zeros, a '+' sign or more than 15 digits are always kept as text."),
                OptionSpec(name="pretty", label="Pretty-print the output", type="checkbox", default=True),
            ],
        ),
        ToolSpec(
            id="json-format", name="JSON formatter & validator",
            description="Check that JSON is valid and re-indent or minify it without changing any values.",
            categories=["data"], from_format="JSON · TXT", to_format="JSON",
            endpoint="/api/convert/json-format", accept=[".json", ".txt"],
            keywords=["validate", "pretty", "minify", "lint", "format", "txt"],
            options=[
                OptionSpec(name="mode", label="Output", type="select", default="pretty", required=True,
                           choices=_choices(("pretty", "Pretty-printed"), ("minify", "Minified"))),
                OptionSpec(name="indent", label="Indent", type="select", default="2",
                           choices=_choices(("2", "2 spaces"), ("4", "4 spaces"), ("tab", "Tab")),
                           visible_when={"mode": ["pretty"]}),
            ],
            caution="A .txt file is accepted only if its content is valid JSON.",
        ),
    ]
    return tools
