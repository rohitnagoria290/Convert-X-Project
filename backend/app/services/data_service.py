"""Spreadsheet and data conversions: CSV, XLSX and JSON.

Design rules:
  * Values are never silently changed. Cells stay text unless the user opts in to
    number detection, and even then leading zeros, '+' prefixes and >15-digit
    numbers stay text.
  * Malformed input produces an error that says where the problem is, rather than a
    best-guess output.
  * Text that looks like a spreadsheet formula is stored as text, never as a formula.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
from decimal import Decimal
from itertools import zip_longest
from pathlib import Path
from typing import Any, Iterable

from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.utils.exceptions import IllegalCharacterError

from app.core.exceptions import InvalidFile, InvalidOption, OutputTooLarge
from app.core.validation import check_zip_container
from app.schemas.conversion import SheetInfo, WorkbookInfo
from app.schemas.options import (
    CsvToJsonOptions,
    CsvToXlsxOptions,
    JsonFormatOptions,
    JsonToCsvOptions,
    XlsxToCsvOptions,
)
from app.services.conversion_service import ConversionContext, ConversionOutput
from app.utils.archive import ZipBuilder
from app.utils.file_helpers import human_size, safe_filename, safe_stem
from app.utils.text import decode_utf8

CSV_EXTENSIONS = frozenset({".csv"})
XLSX_EXTENSIONS = frozenset({".xlsx"})
JSON_EXTENSIONS = frozenset({".json"})
JSON_OR_TEXT_EXTENSIONS = frozenset({".json", ".txt"})

ALL_SHEETS = "__all__"
XLSX_MAX_ROWS = 1_048_576
XLSX_MAX_COLUMNS = 16_384
XLSX_MAX_CELL_CHARS = 32_767
_DELIMITERS = (",", ";", "\t", "|")
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_INT = re.compile(r"0|-?[1-9]\d{0,14}")
_DEC = re.compile(r"-?(?:0|[1-9]\d{0,14})\.\d{1,14}")

csv.field_size_limit(10_000_000)


# -- shared helpers --------------------------------------------------------------------------------
def infer_scalar(value: str) -> int | float | bool | str:
    """Opt-in 'auto' typing. Anything ambiguous (leading zeros, '+', exponents, long digits) stays text."""
    if _INT.fullmatch(value):
        return int(value)
    if _DEC.fullmatch(value) and len(value.replace("-", "").replace(".", "")) <= 15:
        return float(value)
    if value in ("true", "True", "TRUE"):
        return True
    if value in ("false", "False", "FALSE"):
        return False
    return value


def _guess_delimiter(text: str) -> str:
    first_line = next((line for line in text.splitlines() if line.strip()), "")
    best, best_count = ",", 1
    for candidate in _DELIMITERS:
        try:
            fields = len(next(csv.reader([first_line], delimiter=candidate)))
        except (csv.Error, StopIteration):
            continue
        if fields > best_count:
            best, best_count = candidate, fields
    return best


def read_csv_rows(path: Path, delimiter: str) -> tuple[list[list[str]], str]:
    text = decode_utf8(path.read_bytes(), "CSV file")
    used = _guess_delimiter(text) if delimiter == "auto" else delimiter
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=used, strict=True)
    rows: list[list[str]] = []
    try:
        for row in reader:
            if row:  # blank lines carry no data
                rows.append(row)
    except csv.Error as exc:
        raise InvalidFile(f"This CSV is malformed near line {reader.line_num}: {exc}.") from None
    if not rows:
        raise InvalidFile("This CSV file has no data.")
    return rows, used


def _delimiter_name(delimiter: str) -> str:
    return {",": "comma", ";": "semicolon", "\t": "tab", "|": "pipe"}.get(delimiter, repr(delimiter))


def _protect(value: str, enabled: bool) -> str:
    return "'" + value if enabled and value.startswith(_FORMULA_PREFIXES) else value


def _check_output_size(handle: io.TextIOBase, limit: int) -> None:
    if handle.tell() > limit:
        raise OutputTooLarge("The result is larger than the allowed limit.")


# -- CSV -> XLSX -----------------------------------------------------------------------------------
def csv_to_xlsx(ctx: ConversionContext, options: CsvToXlsxOptions) -> ConversionOutput:
    source = ctx.source
    rows, delimiter = read_csv_rows(source.path, options.delimiter)
    if len(rows) > XLSX_MAX_ROWS:
        raise InvalidFile(f"This CSV has {len(rows):,} rows; Excel's limit is {XLSX_MAX_ROWS:,}.")

    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet("Sheet1")
    infer = options.type_handling == "auto"
    widest = ragged = 0
    expected = len(rows[0])
    for number, row in enumerate(rows, start=1):
        widest = max(widest, len(row))
        if widest > XLSX_MAX_COLUMNS:
            raise InvalidFile(f"Row {number} has more than Excel's limit of {XLSX_MAX_COLUMNS:,} columns.")
        ragged += len(row) != expected
        cells: list[Any] = []
        for value in row:
            if len(value) > XLSX_MAX_CELL_CHARS:
                raise InvalidFile(f"A cell in row {number} is longer than Excel's {XLSX_MAX_CELL_CHARS:,}-character limit.")
            cells.append(_xlsx_value(sheet, value, infer, number))
        sheet.append(cells)

    out = ctx.new_output_path(".xlsx")
    workbook.save(out)

    notes = [f"Detected delimiter: {_delimiter_name(delimiter)}." if options.delimiter == "auto"
             else f"Used delimiter: {_delimiter_name(delimiter)}."]
    notes.append("Numbers were converted; values with leading zeros or very long digit strings were kept as text."
                 if infer else "All values were kept exactly as text.")
    notes.append("Text starting with '=' is stored as text, not as a formula.")
    if ragged:
        notes.append(f"{ragged} row(s) have a different number of columns than the first row.")
    return ConversionOutput(
        path=out, filename=safe_filename(source.original_name, ".xlsx"),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", notes=notes,
        stats={"rows": len(rows), "columns": widest, "output_size": human_size(out.stat().st_size)},
    )


def _xlsx_value(sheet: Any, value: str, infer: bool, row_number: int) -> Any:
    if value == "":
        return None
    if infer:
        typed = infer_scalar(value)
        if not isinstance(typed, str):
            return typed
    try:
        cell = WriteOnlyCell(sheet, value=value)
    except IllegalCharacterError:
        raise InvalidFile(
            f"Row {row_number} contains a control character that XLSX files cannot store."
        ) from None
    cell.data_type = "s"  # force text so '=...' is never interpreted as a formula
    return cell


# -- XLSX -> CSV -----------------------------------------------------------------------------------
def _open_workbook(path: Path, max_uncompressed: int, data_only: bool = True):
    check_zip_container(path, max_uncompressed, "XLSX")
    try:
        return load_workbook(path, read_only=True, data_only=data_only)
    except Exception:
        raise InvalidFile("This is not a valid XLSX workbook. It may be corrupted or password-protected.") from None


def _is_formula(value: Any) -> bool:
    return isinstance(value, str) and value.startswith("=")


def inspect_xlsx(ctx: ConversionContext) -> WorkbookInfo:
    workbook = _open_workbook(ctx.source.path, ctx.settings.max_decompressed_bytes)
    try:
        sheets = [SheetInfo(name=ws.title, rows=ws.max_row, columns=ws.max_column) for ws in workbook.worksheets]
    except Exception:
        raise InvalidFile("This workbook could not be read.") from None
    finally:
        workbook.close()
    if not sheets:
        raise InvalidFile("This workbook has no worksheets.")
    return WorkbookInfo(sheets=sheets)


def _cell_text(value: Any, protect: bool) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, dt.datetime):
        return value.date().isoformat() if value.time() == dt.time(0) else value.isoformat()
    if isinstance(value, (dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, str):
        return _protect(value, protect)
    return str(value)


def _write_sheet_csv(worksheet: Any, formula_sheet: Any, dest: Path, options: XlsxToCsvOptions,
                     limit: int) -> tuple[int, int, int]:
    """Stream one worksheet to `dest`. Returns (rows, columns, formulas_without_a_saved_result).

    `worksheet` yields saved values; `formula_sheet` is the same sheet read in formula mode. A formula the
    file never calculated has no saved value: it is exported empty, but its row/column are still kept
    (so no data is silently dropped) and the caller reports how many there were.
    """
    width = last_row = uncached = 0
    pairs = zip_longest(worksheet.iter_rows(values_only=True), formula_sheet.iter_rows(values_only=True), fillvalue=())
    for index, (row, formula_row) in enumerate(pairs, start=1):
        for col in range(1, max(len(row), len(formula_row)) + 1):
            value = row[col - 1] if col <= len(row) else None
            no_result = value is None and col <= len(formula_row) and _is_formula(formula_row[col - 1])
            uncached += no_result
            if no_result or (value is not None and value != ""):
                width = max(width, col)
                last_row = index
    if last_row == 0:
        return 0, 0, 0

    encoding = "utf-8-sig" if options.utf8_bom else "utf-8"
    with dest.open("w", encoding=encoding, newline="") as handle:
        writer = csv.writer(handle, delimiter=options.delimiter, lineterminator="\r\n")
        for index, row in enumerate(worksheet.iter_rows(values_only=True), start=1):
            if index > last_row:
                break
            cells = [_cell_text(v, options.escape_formulas) for v in row[:width]]
            cells += [""] * (width - len(cells))
            writer.writerow(cells)
            if index % 5000 == 0:
                _check_output_size(handle, limit)
        _check_output_size(handle, limit)
    return last_row, width, uncached


def xlsx_to_csv(ctx: ConversionContext, options: XlsxToCsvOptions) -> ConversionOutput:
    source = ctx.source
    limit = ctx.settings.max_decompressed_bytes
    workbook = _open_workbook(source.path, limit)
    formula_book = _open_workbook(source.path, limit, data_only=False)
    uncached = 0
    try:
        sheets = list(workbook.worksheets)
        if not sheets:
            raise InvalidFile("This workbook has no worksheets.")
        names = [ws.title for ws in sheets]
        base = safe_stem(source.original_name)
        notes: list[str] = []

        if options.sheet == ALL_SHEETS:
            out = ctx.new_output_path(".zip")
            exported, skipped = 0, []
            with ZipBuilder(out, limit) as archive:
                for ws in sheets:
                    part = ctx.new_output_path(".csv")
                    rows, _, missing = _write_sheet_csv(ws, formula_book[ws.title], part, options, limit)
                    uncached += missing
                    if rows == 0:
                        skipped.append(ws.title)
                        part.unlink(missing_ok=True)
                        continue
                    archive.add_file(f"{ws.title}.csv", part)
                    part.unlink()
                    exported += 1
            if exported == 0:
                raise InvalidFile("Every sheet in this workbook is empty.")
            if skipped:
                notes.append(f"Empty sheets were skipped: {', '.join(skipped)}.")
            notes.append(f"Exported {exported} sheet(s), one CSV file each.")
            result = ConversionOutput(
                path=out, filename=f"{base}-csv.zip", media_type="application/zip", notes=notes,
                stats={"sheets": exported},
            )
        else:
            if options.sheet == "":
                target = sheets[0]
                if len(sheets) > 1:
                    notes.append(f"This workbook has {len(sheets)} sheets ({', '.join(names)}). "
                                 f"Only the first sheet, '{target.title}', was converted. "
                                 "Choose a sheet or 'All sheets' to export the others.")
            elif options.sheet in names:
                target = sheets[names.index(options.sheet)]
            else:
                raise InvalidOption(f"This workbook has no sheet named '{options.sheet}'. Available sheets: "
                                    f"{', '.join(names)}.")
            out = ctx.new_output_path(".csv")
            rows, cols, uncached = _write_sheet_csv(target, formula_book[target.title], out, options, limit)
            if rows == 0:
                raise InvalidFile(f"The sheet '{target.title}' is empty.")
            notes.append(f"Converted sheet: '{target.title}'.")
            result = ConversionOutput(
                path=out, filename=safe_filename(source.original_name, ".csv"),
                media_type="text/csv; charset=utf-8", notes=notes,
                stats={"rows": rows, "columns": cols, "output_size": human_size(out.stat().st_size)},
            )
    finally:
        workbook.close()
        formula_book.close()
    result.notes.append("Formula cells export their last saved value; dates are written as ISO dates (YYYY-MM-DD).")
    if uncached:
        result.notes.append(
            f"{uncached} formula cell(s) have no saved result (the workbook was never calculated in Excel or "
            "LibreOffice), so they were exported as empty cells. Open and re-save the file in a spreadsheet "
            "app first to include their values."
        )
        result.stats["formulas_without_result"] = uncached
    return result


# -- JSON ------------------------------------------------------------------------------------------
class _DuplicateKey(ValueError):
    pass


class _BadConstant(ValueError):
    pass


def _reject_constant(name: str) -> None:
    raise _BadConstant(name)


def _object_without_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKey(key)
        result[key] = value
    return result


def parse_json(path: Path) -> tuple[str, Any]:
    """Strictly parse a UTF-8 JSON file. Returns (text, value); numbers keep their exact decimal form."""
    text = decode_utf8(path.read_bytes(), "file")
    try:
        value = json.loads(text, object_pairs_hook=_object_without_duplicates, parse_float=Decimal,
                           parse_constant=_reject_constant)
    except json.JSONDecodeError as exc:
        raise InvalidFile(f"Invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}.") from None
    except _DuplicateKey as exc:
        raise InvalidFile(f"Invalid JSON: the key '{exc.args[0]}' appears more than once in the same object.") from None
    except _BadConstant as exc:
        raise InvalidFile(f"Invalid JSON: {exc.args[0]} is not allowed in standard JSON.") from None
    except RecursionError:
        raise InvalidFile("This JSON is nested too deeply to process.") from None
    except ValueError:
        raise InvalidFile("This JSON contains a number that is too large to process.") from None
    return text, value


def _json_default(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    raise TypeError


def _flatten(record: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    flat: dict[str, Any] = {}
    for key, value in record.items():
        name = f"{prefix}{key}"
        if isinstance(value, dict) and value:
            parts = _flatten(value, f"{name}.").items()
        elif isinstance(value, dict):
            parts = [(name, "{}")]
        elif isinstance(value, list):
            parts = [(name, json.dumps(value, ensure_ascii=False, default=_json_default))]
        else:
            parts = [(name, value)]
        for part_name, part_value in parts:
            if part_name in flat:
                raise InvalidFile(f"Two fields would both become the column '{part_name}'. Rename one and retry.")
            flat[part_name] = part_value
    return flat


def _json_cell(value: Any, protect: bool) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Decimal):
        return f"{value:f}"
    if isinstance(value, str):
        return _protect(value, protect)
    return str(value)


def json_to_csv(ctx: ConversionContext, options: JsonToCsvOptions) -> ConversionOutput:
    source = ctx.source
    _, data = parse_json(source.path)
    notes: list[str] = []

    if isinstance(data, dict):
        records = [data]
        notes.append("The JSON is a single object, so it became one row.")
    elif isinstance(data, list):
        for index, item in enumerate(data, start=1):
            if not isinstance(item, dict):
                raise InvalidFile(
                    f"Item {index} is not an object. Expected an array of objects such as "
                    '[{"name": "A", "age": 1}, {"name": "B", "age": 2}].'
                )
        records = data
    else:
        raise InvalidFile("The top level of this JSON must be an array of objects (or a single object).")
    if not records:
        raise InvalidFile("This JSON array is empty, so there is nothing to convert.")

    try:
        flat = [_flatten(record) for record in records]
    except RecursionError:
        raise InvalidFile("This JSON is nested too deeply to flatten.") from None
    columns = list(dict.fromkeys(key for row in flat for key in row))
    if any(isinstance(value, (dict, list)) for record in records for value in record.values()):
        notes.append("Nested objects became dotted column names (a.b); arrays are stored as JSON text in one cell.")

    out = ctx.new_output_path(".csv")
    limit = ctx.settings.max_decompressed_bytes
    with out.open("w", encoding="utf-8-sig" if options.utf8_bom else "utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter=options.delimiter, lineterminator="\r\n")
        writer.writerow([_protect(c, options.escape_formulas) for c in columns])
        for index, row in enumerate(flat, start=1):
            writer.writerow([_json_cell(row.get(c), options.escape_formulas) for c in columns])
            if index % 5000 == 0:
                _check_output_size(handle, limit)
        _check_output_size(handle, limit)
    return ConversionOutput(
        path=out, filename=safe_filename(source.original_name, ".csv"), media_type="text/csv; charset=utf-8",
        notes=notes, stats={"rows": len(flat), "columns": len(columns), "output_size": human_size(out.stat().st_size)},
    )


def csv_to_json(ctx: ConversionContext, options: CsvToJsonOptions) -> ConversionOutput:
    source = ctx.source
    rows, delimiter = read_csv_rows(source.path, options.delimiter)
    header, body = rows[0], rows[1:]

    blank = [i for i, name in enumerate(header, start=1) if not name.strip()]
    if blank:
        raise InvalidFile(f"Column {blank[0]} in the header row has no name. Every column needs a name.")
    seen: set[str] = set()
    for name in header:
        if name in seen:
            raise InvalidFile(f"The column name '{name}' appears more than once in the header row.")
        seen.add(name)

    infer = options.type_handling == "auto"
    records: list[dict[str, Any]] = []
    for number, row in enumerate(body, start=1):
        if len(row) != len(header):
            raise InvalidFile(
                f"Data row {number} has {len(row)} value(s) but the header has {len(header)} column(s)."
            )
        records.append({k: (infer_scalar(v) if infer else v) for k, v in zip(header, row)})

    out = ctx.new_output_path(".json")
    text = json.dumps(records, ensure_ascii=False, indent=2 if options.pretty else None,
                      separators=None if options.pretty else (",", ":"))
    out.write_text(text + "\n", encoding="utf-8")
    notes = [f"Detected delimiter: {_delimiter_name(delimiter)}." if options.delimiter == "auto"
             else f"Used delimiter: {_delimiter_name(delimiter)}."]
    notes.append("Numbers and true/false were converted; values with leading zeros stayed text."
                 if infer else "All values were kept exactly as text strings.")
    if not records:
        notes.append("The CSV has a header but no data rows, so the result is an empty array.")
    return ConversionOutput(
        path=out, filename=safe_filename(source.original_name, ".json"), media_type="application/json",
        notes=notes, stats={"records": len(records), "fields": len(header),
                            "output_size": human_size(out.stat().st_size)},
    )


# -- JSON format / validate ----------------------------------------------------------------------------
_TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|[{}\[\],:]|[^\s{}\[\],:"]+')


def reformat_json(text: str, indent: str | None) -> str:
    """Re-indent (indent given) or minify (indent=None) *already validated* JSON.

    Works on tokens, so strings, escapes and number spellings (1.10, 1e5) are preserved exactly.
    """
    out: list[str] = []
    depth = 0
    pending: str | None = None
    colon = ": " if indent is not None else ":"

    def newline() -> None:
        if indent is not None:
            out.append("\n" + indent * depth)

    for match in _TOKEN.finditer(text):
        token = match.group()
        if pending is not None:
            if token in ("}", "]"):
                out.append(pending + token)
                pending = None
                continue
            out.append(pending)
            depth += 1
            newline()
            pending = None
        if token in ("{", "["):
            pending = token
        elif token in ("}", "]"):
            depth -= 1
            newline()
            out.append(token)
        elif token == ",":
            out.append(",")
            newline()
        elif token == ":":
            out.append(colon)
        else:
            out.append(token)
    return "".join(out)


def format_json(ctx: ConversionContext, options: JsonFormatOptions) -> ConversionOutput:
    source = ctx.source
    text, value = parse_json(source.path)
    unit = {"2": "  ", "4": "    ", "tab": "\t"}[options.indent]
    formatted = reformat_json(text, unit if options.mode == "pretty" else None)
    out = ctx.new_output_path(".json")
    out.write_text(formatted + "\n", encoding="utf-8")

    if isinstance(value, list):
        kind, size = "array", len(value)
    elif isinstance(value, dict):
        kind, size = "object", len(value)
    else:
        kind, size = type(value).__name__, 1
    notes = ["The JSON is valid. Keys, values and number formats were not changed, only whitespace."]
    return ConversionOutput(
        path=out, filename=safe_filename(source.original_name, ".json"), media_type="application/json",
        notes=notes, stats={"valid": True, "top_level": kind, "items": size,
                            "input_size": human_size(source.size), "output_size": human_size(out.stat().st_size)},
    )
