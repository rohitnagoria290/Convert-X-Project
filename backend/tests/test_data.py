from __future__ import annotations

import csv
import io
import json
import zipfile

import pytest
from openpyxl import load_workbook

from tests import factories as f
from tests.conftest import download, upload

CONVERT = "/api/convert"


def run(client, path, name, content, **data):
    return upload(client, f"{CONVERT}{path}", name, content, data=data)


def fetch(client, response) -> bytes:
    assert response.status_code == 200, response.text
    return download(client, response.json()).content


def parse_csv(raw: bytes, delimiter=",") -> list[list[str]]:
    return list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), delimiter=delimiter))


# -- CSV -> XLSX ---------------------------------------------------------------------------------
def test_csv_to_xlsx_round_trip_keeps_leading_zeros_and_names(client):
    source = f.csv_bytes([["Name", "ZIP code", "Qty"], ["Asha", "00123", "5"], ["Ravi", "40001", "7"]])
    sheet = load_workbook(io.BytesIO(fetch(client, run(client, "/csv-to-xlsx", "p.csv", source)))).active
    rows = [[c.value for c in row] for row in sheet.iter_rows()]
    assert rows[0] == ["Name", "ZIP code", "Qty"]
    assert rows[1] == ["Asha", "00123", 5]  # leading zeros preserved, plain numbers become numbers
    assert rows[2][2] == 7 and isinstance(rows[2][2], int)


def test_csv_to_xlsx_text_mode_keeps_everything_as_text(client):
    source = f.csv_bytes([["a", "b"], ["1", "2.50"]])
    sheet = load_workbook(io.BytesIO(fetch(client, run(client, "/csv-to-xlsx", "p.csv", source,
                                                       type_handling="text")))).active
    assert [c.value for c in sheet[2]] == ["1", "2.50"]


def test_csv_to_xlsx_never_creates_formulas(client):
    source = f.csv_bytes([["cmd"], ["=1+1"], ["=HYPERLINK(\"http://evil\",\"x\")"], ["+SUM(A1)"]])
    sheet = load_workbook(io.BytesIO(fetch(client, run(client, "/csv-to-xlsx", "p.csv", source)))).active
    for row in list(sheet.iter_rows())[1:]:
        assert row[0].data_type == "s", row[0].value
    assert sheet["A2"].value == "=1+1"


def test_csv_to_xlsx_auto_keeps_risky_numbers_as_text(client):
    source = f.csv_bytes([["v"], ["007"], ["+919876543210"], ["12345678901234567890"], ["1e5"], ["-0"], ["12"]])
    sheet = load_workbook(io.BytesIO(fetch(client, run(client, "/csv-to-xlsx", "p.csv", source)))).active
    values = [row[0].value for row in sheet.iter_rows(min_row=2)]
    assert values == ["007", "+919876543210", "12345678901234567890", "1e5", "-0", 12]


@pytest.mark.parametrize("delimiter,expected", [(";", "semicolon"), ("\t", "tab"), ("|", "pipe"), (",", "comma")])
def test_csv_to_xlsx_detects_delimiters(client, delimiter, expected):
    source = f.csv_bytes([["a", "b", "c"], ["1", "2", "3"]], delimiter=delimiter)
    response = run(client, "/csv-to-xlsx", "p.csv", source)
    sheet = load_workbook(io.BytesIO(fetch(client, response))).active
    assert [c.value for c in sheet[1]] == ["a", "b", "c"]
    assert any(expected in note for note in response.json()["notes"])


def test_csv_to_xlsx_handles_utf8_quotes_and_multiline_cells(client):
    source = 'name,note\n"Zoë","line1\nline2, with ""quotes"""\nहिन्दी,日本語\n'.encode()
    sheet = load_workbook(io.BytesIO(fetch(client, run(client, "/csv-to-xlsx", "p.csv", source)))).active
    assert sheet["A2"].value == "Zoë" and sheet["B2"].value == 'line1\nline2, with "quotes"'
    assert sheet["A3"].value == "हिन्दी" and sheet["B3"].value == "日本語"


def test_csv_with_bom_does_not_corrupt_the_first_column_name(client):
    source = b"\xef\xbb\xbfid,name\n1,A\n"
    sheet = load_workbook(io.BytesIO(fetch(client, run(client, "/csv-to-xlsx", "p.csv", source)))).active
    assert sheet["A1"].value == "id"


def test_csv_to_xlsx_rejects_malformed_quoting_with_line_number(client):
    response = run(client, "/csv-to-xlsx", "p.csv", b'a,b\n1,"unterminated\n2,3\n')
    assert response.status_code == 422
    assert "malformed" in response.json()["error"]["message"] and "line" in response.json()["error"]["message"]


def test_csv_to_xlsx_rejects_non_utf8(client):
    response = run(client, "/csv-to-xlsx", "p.csv", b"name,city\nJos\xe9,Madrid\n")
    assert response.status_code == 422 and "UTF-8" in response.json()["error"]["message"]


def test_csv_to_xlsx_rejects_control_characters_instead_of_corrupting(client):
    response = run(client, "/csv-to-xlsx", "p.csv", b"a,b\n1,bad\x01value\n")
    assert response.status_code == 422 and "control character" in response.json()["error"]["message"]


def test_csv_to_xlsx_notes_rows_with_unexpected_column_counts(client):
    response = run(client, "/csv-to-xlsx", "p.csv", b"a,b,c\n1,2\n1,2,3,4\n")
    assert response.status_code == 200
    assert any("different number of columns" in n for n in response.json()["notes"])


def test_empty_csv_is_rejected(client):
    assert run(client, "/csv-to-xlsx", "p.csv", b"\n\n\n").status_code == 422


# -- XLSX -> CSV ---------------------------------------------------------------------------------
def test_xlsx_to_csv_first_sheet_and_explains_which_sheet_was_used(client):
    book = f.xlsx_bytes({"People": [["name", "zip"], ["Asha", "00123"]], "Other": [["x"], ["y"]]})
    response = run(client, "/xlsx-to-csv", "book.xlsx", book)
    assert parse_csv(fetch(client, response)) == [["name", "zip"], ["Asha", "00123"]]
    notes = " ".join(response.json()["notes"])
    assert "People" in notes and "Other" in notes and "2 sheets" in notes


def test_xlsx_to_csv_chooses_a_named_sheet(client):
    book = f.xlsx_bytes({"A": [["a"], ["1"]], "B": [["b"], ["2"]]})
    assert parse_csv(fetch(client, run(client, "/xlsx-to-csv", "b.xlsx", book, sheet="B"))) == [["b"], ["2"]]


def test_xlsx_to_csv_all_sheets_as_zip(client):
    book = f.xlsx_bytes({"A": [["a"], ["1"]], "B": [["b"], ["2"]], "Empty": []})
    response = run(client, "/xlsx-to-csv", "b.xlsx", book, sheet="__all__")
    archive = zipfile.ZipFile(io.BytesIO(fetch(client, response)))
    assert sorted(archive.namelist()) == ["A.csv", "B.csv"]
    assert any("Empty" in n for n in response.json()["notes"])


def test_xlsx_to_csv_unknown_sheet_lists_the_available_ones(client):
    response = run(client, "/xlsx-to-csv", "b.xlsx", f.xlsx_bytes(), sheet="Nope")
    assert response.status_code == 422 and "People" in response.json()["error"]["message"]


def test_xlsx_to_csv_formats_values_predictably(client):
    import datetime as dt

    book = f.xlsx_bytes({"S": [["when", "flag", "ratio", "n", "txt"],
                               [dt.datetime(2024, 1, 31), True, 0.1, 3, "caf\u00e9"],
                               [dt.datetime(2024, 1, 31, 13, 5), False, 2.5, 4, None]]})
    rows = parse_csv(fetch(client, run(client, "/xlsx-to-csv", "b.xlsx", book)))
    assert rows[1] == ["2024-01-31", "TRUE", "0.1", "3", "café"]
    assert rows[2] == ["2024-01-31T13:05:00", "FALSE", "2.5", "4", ""]


def test_xlsx_to_csv_options_delimiter_bom_and_formula_escape(client):
    book = f.xlsx_bytes({"S": [["v"], ["=2+2"], ["-5"], ["plain"]]}, text_formulas=True)
    raw = fetch(client, run(client, "/xlsx-to-csv", "b.xlsx", book, delimiter=";", utf8_bom="true",
                            escape_formulas="true"))
    assert raw.startswith(b"\xef\xbb\xbf")
    assert [r[0] for r in parse_csv(raw, ";")] == ["v", "'=2+2", "'-5", "plain"]


def test_xlsx_to_csv_leaves_cells_untouched_by_default(client):
    book = f.xlsx_bytes({"S": [["v"], ["=2+2"], ["-5"]]}, text_formulas=True)
    raw = fetch(client, run(client, "/xlsx-to-csv", "b.xlsx", book))
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert [r[0] for r in parse_csv(raw)] == ["v", "=2+2", "-5"]


def test_xlsx_formula_without_a_saved_result_exports_empty_and_the_note_says_why(client):
    # openpyxl writes the formula but no cached value, like a file that was never opened in Excel.
    book = f.xlsx_bytes({"S": [["v"], ["=2+2"]]})
    response = run(client, "/xlsx-to-csv", "b.xlsx", book)
    assert parse_csv(fetch(client, response)) == [["v"], [""]]  # the row is kept, not silently dropped
    notes = " ".join(response.json()["notes"])
    assert "last saved value" in notes and "1 formula cell(s) have no saved result" in notes
    assert response.json()["stats"]["formulas_without_result"] == 1


def test_xlsx_that_is_a_zip_but_not_a_workbook_is_rejected(client):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("readme.txt", "hello")
    response = run(client, "/xlsx-to-csv", "x.xlsx", buf.getvalue())
    assert response.status_code == 422 and "not a valid XLSX" in response.json()["error"]["message"]


def test_xlsx_with_text_bytes_is_rejected(client):
    assert run(client, "/xlsx-to-csv", "x.xlsx", b"id,name\n1,A\n").status_code == 422


def test_inspect_xlsx_lists_sheets(client):
    book = f.xlsx_bytes({"One": [["a"], ["1"], ["2"]], "Two": [["b"]]})
    response = upload(client, "/api/inspect/xlsx", "b.xlsx", book)
    assert response.status_code == 200
    assert [s["name"] for s in response.json()["sheets"]] == ["One", "Two"]


# -- JSON -> CSV ---------------------------------------------------------------------------------
def test_json_to_csv_basic_with_union_of_keys_in_first_seen_order(client):
    data = [{"id": 1, "name": "A"}, {"id": 2, "city": "Pune"}]
    rows = parse_csv(fetch(client, run(client, "/json-to-csv", "d.json", f.json_bytes(data))))
    assert rows == [["id", "name", "city"], ["1", "A", ""], ["2", "", "Pune"]]


def test_json_to_csv_preserves_strings_numbers_and_exact_decimals(client):
    raw = b'[{"zip": "00123", "price": 1.10, "big": 12345678901234567890, "ok": true, "none": null, "e": 1e3}]'
    rows = parse_csv(fetch(client, run(client, "/json-to-csv", "d.json", raw)))
    assert rows[1] == ["00123", "1.10", "12345678901234567890", "true", "", "1000"]


def test_json_to_csv_flattens_nested_objects_and_keeps_arrays_as_json(client):
    data = [{"id": 1, "user": {"name": "A", "geo": {"lat": 1.5}}, "tags": ["x", "y"], "empty": {}}]
    response = run(client, "/json-to-csv", "d.json", f.json_bytes(data))
    rows = parse_csv(fetch(client, response))
    assert rows[0] == ["id", "user.name", "user.geo.lat", "tags", "empty"]
    assert rows[1] == ["1", "A", "1.5", '["x", "y"]', "{}"]
    assert any("Nested" in n for n in response.json()["notes"])


def test_json_to_csv_single_object_becomes_one_row(client):
    response = run(client, "/json-to-csv", "d.json", b'{"a": 1, "b": "x"}')
    assert parse_csv(fetch(client, response)) == [["a", "b"], ["1", "x"]]
    assert any("single object" in n for n in response.json()["notes"])


def test_json_to_csv_unicode_and_bom(client):
    raw = fetch(client, run(client, "/json-to-csv", "d.json", f.json_bytes([{"नाम": "आशा"}]), utf8_bom="true"))
    assert raw.startswith(b"\xef\xbb\xbf") and parse_csv(raw) == [["नाम"], ["आशा"]]


@pytest.mark.parametrize("payload,fragment", [
    (b'[{"a": 1,}]', "line 1"),
    (b'{"a": 1', "Invalid JSON"),
    (b'[{"a": NaN}]', "NaN"),
    (b'[{"a": 1, "a": 2}]', "more than once"),
    (b'[1, 2, 3]', "Item 1 is not an object"),
    (b'[{"a": 1}, "text"]', "Item 2 is not an object"),
    (b'"just a string"', "top level"),
    (b'42', "top level"),
    (b'[]', "empty"),
    (b'[{"a.b": 1, "a": {"b": 2}}]', "both become"),
    (b'', "empty"),
])
def test_json_to_csv_gives_useful_validation_errors(client, payload, fragment):
    response = run(client, "/json-to-csv", "d.json", payload)
    assert response.status_code == 422, response.text
    assert fragment in response.json()["error"]["message"]


def test_json_error_reports_line_and_column(client):
    response = run(client, "/json-to-csv", "d.json", b'[\n  {"a": 1},\n  {"b": oops}\n]')
    message = response.json()["error"]["message"]
    assert response.status_code == 422 and "line 3" in message and "column" in message


def test_deeply_nested_json_is_rejected_not_crashed(client):
    response = run(client, "/json-to-csv", "d.json", b"[" * 100_000 + b"]" * 100_000)
    assert response.status_code == 422 and "nested" in response.json()["error"]["message"]


def test_json_to_csv_neutralise_formulas_option(client):
    data = [{"v": "=cmd()"}, {"v": "-5"}, {"v": -5}]
    raw = fetch(client, run(client, "/json-to-csv", "d.json", f.json_bytes(data), escape_formulas="true"))
    assert [r[0] for r in parse_csv(raw)] == ["v", "'=cmd()", "'-5", "-5"]  # real numbers untouched


# -- CSV -> JSON ---------------------------------------------------------------------------------
def test_csv_to_json_keeps_everything_as_text_by_default(client):
    source = f.csv_bytes([["id", "zip", "name"], ["1", "00123", "Asha"], ["2", "40001", "Ravi"]])
    data = json.loads(fetch(client, run(client, "/csv-to-json", "d.csv", source)))
    assert data == [{"id": "1", "zip": "00123", "name": "Asha"}, {"id": "2", "zip": "40001", "name": "Ravi"}]


def test_csv_to_json_auto_types_but_protects_leading_zeros(client):
    source = f.csv_bytes([["id", "zip", "price", "ok"], ["1", "00123", "2.50", "true"]])
    data = json.loads(fetch(client, run(client, "/csv-to-json", "d.csv", source, type_handling="auto")))
    assert data == [{"id": 1, "zip": "00123", "price": 2.5, "ok": True}]


def test_csv_to_json_minified_and_unicode_not_escaped(client):
    raw = fetch(client, run(client, "/csv-to-json", "d.csv", "नाम,शहर\nआशा,पुणे\n".encode(), pretty="false"))
    assert raw.decode().strip() == '[{"नाम":"आशा","शहर":"पुणे"}]'


@pytest.mark.parametrize("payload,fragment", [
    (b"a,a\n1,2\n", "more than once"),
    (b"a,,c\n1,2,3\n", "no name"),
    (b"a,b\n1,2,3\n", "Data row 1 has 3"),
    (b"a,b,c\n1,2\n", "Data row 1 has 2"),
])
def test_csv_to_json_rejects_ambiguous_tables_instead_of_guessing(client, payload, fragment):
    response = run(client, "/csv-to-json", "d.csv", payload)
    assert response.status_code == 422 and fragment in response.json()["error"]["message"]


def test_csv_to_json_header_only_gives_empty_array_with_a_note(client):
    response = run(client, "/csv-to-json", "d.csv", b"a,b\n")
    assert json.loads(fetch(client, response)) == []
    assert any("no data rows" in n for n in response.json()["notes"])


# -- JSON format / validate ------------------------------------------------------------------------
def test_json_format_pretty_changes_only_whitespace(client):
    source = b'{"b":[1,2.50,1e5,{"x":"a\\u00e9\\n"}],"a":{},"c":[],"d":null,"e":true}'
    raw = fetch(client, run(client, "/json-format", "d.json", source, mode="pretty", indent="2"))
    text = raw.decode()
    assert text == (
        '{\n  "b": [\n    1,\n    2.50,\n    1e5,\n    {\n      "x": "a\\u00e9\\n"\n    }\n  ],\n'
        '  "a": {},\n  "c": [],\n  "d": null,\n  "e": true\n}\n'
    )
    assert json.loads(text) == json.loads(source)


def test_json_format_minify_and_tab_indent(client):
    source = b'{ "a" : [ 1 , 2 ] , "s": "keep  spaces , : { }" }'
    assert fetch(client, run(client, "/json-format", "d.json", source, mode="minify")).decode().strip() == \
        '{"a":[1,2],"s":"keep  spaces , : { }"}'
    tabbed = fetch(client, run(client, "/json-format", "d.json", b'{"a":[1]}', mode="pretty", indent="tab")).decode()
    assert tabbed == '{\n\t"a": [\n\t\t1\n\t]\n}\n'


def test_json_format_handles_strings_with_escaped_quotes_and_backslashes(client):
    source = r'{"p": "C:\\dir\\\"quoted\"", "q": "}"}'.encode()
    expected = r'{"p":"C:\\dir\\\"quoted\"","q":"}"}'
    text = fetch(client, run(client, "/json-format", "d.json", source, mode="minify")).decode().strip()
    assert text == expected
    assert json.loads(text) == json.loads(source)


def test_json_format_accepts_txt_only_when_it_is_valid_json(client):
    ok = run(client, "/json-format", "notes.txt", b'{"a": 1}')
    assert ok.status_code == 200 and ok.json()["filename"] == "notes.json" and ok.json()["stats"]["valid"] is True
    bad = run(client, "/json-format", "notes.txt", b"this is just prose, not JSON")
    assert bad.status_code == 422 and "Invalid JSON" in bad.json()["error"]["message"]


def test_json_format_reports_top_level_shape(client):
    stats = run(client, "/json-format", "d.json", b"[1, 2, 3]").json()["stats"]
    assert stats["top_level"] == "array" and stats["items"] == 3


def test_json_format_rejects_invalid_json_with_position(client):
    response = run(client, "/json-format", "d.json", b'{"a": [1, 2,\n  3 4]}')
    assert response.status_code == 422 and "line 2" in response.json()["error"]["message"]
