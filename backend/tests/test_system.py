"""Health, catalogue, error envelope, and consistency between the catalogue and the real routes."""

from __future__ import annotations

import pytest

from tests import factories as f
from tests.conftest import upload


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": "1.0.0"}
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"


def test_tools_endpoint_lists_implemented_tools(client):
    body = client.get("/api/tools").json()
    ids = {tool["id"] for tool in body["tools"]}
    assert {"image-convert", "pdf-merge", "pdf-split", "csv-to-xlsx", "xlsx-to-csv", "json-to-csv",
            "csv-to-json", "txt-to-pdf", "pdf-to-text", "json-format"} <= ids
    assert body["max_upload_bytes"] == 1024 * 1024
    assert body["result_ttl_minutes"] == 15
    for tool in body["tools"]:
        assert tool["accept"] and tool["name"] and tool["description"]


def test_unknown_route_uses_error_envelope(client):
    response = client.get("/api/nope")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_missing_file_field_is_a_clean_422(client):
    response = client.post("/api/convert/image", data={"target_format": "png"})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "invalid_request"
    assert "file" in error["message"]


def test_invalid_option_is_a_clean_422(client):
    response = upload(client, "/api/convert/image", "a.png", f.png_bytes(), data={"target_format": "gif"})
    assert response.status_code == 422
    assert "target_format" in response.json()["error"]["details"]["fields"]


def test_every_tool_endpoint_exists_in_the_api(client):
    paths = set(client.get("/openapi.json").json()["paths"])
    for tool in client.get("/api/tools").json()["tools"]:
        assert tool["endpoint"] in paths, tool["id"]
        if tool["inspect_endpoint"]:
            assert tool["inspect_endpoint"] in paths


def test_catalogue_is_internally_consistent(client):
    for tool in client.get("/api/tools").json()["tools"]:
        names = [option["name"] for option in tool["options"]]
        assert len(names) == len(set(names)), tool["id"]
        assert set(tool["require_one_of"]) <= set(names), tool["id"]
        for option in tool["options"]:
            if option["type"] == "select" and option["source"] is None:
                values = [choice["value"] for choice in option["choices"]]
                assert option["default"] is None or str(option["default"]) in values, (tool["id"], option["name"])
            for dependency, allowed in (option["visible_when"] or {}).items():
                assert dependency in names, (tool["id"], option["name"])
                controlling = next(o for o in tool["options"] if o["name"] == dependency)
                assert set(allowed) <= {c["value"] for c in controlling["choices"]}, (tool["id"], option["name"])
        assert tool["min_files"] <= tool["max_files"]
        assert tool["multiple"] or tool["max_files"] == 1


SAMPLE = {
    ".png": ("a.png", f.png_bytes), ".jpg": ("a.jpg", f.jpeg_bytes), ".jpeg": ("a.jpeg", f.jpeg_bytes),
    ".webp": ("a.webp", f.webp_bytes), ".bmp": ("a.bmp", f.bmp_bytes),
    ".pdf": ("a.pdf", f.pdf_bytes), ".txt": ("a.txt", lambda: "plain text ü".encode()),
    ".docx": ("a.docx", f.docx_bytes),
    ".csv": ("a.csv", lambda: f.csv_bytes([["id", "name"], ["1", "A"]])),
    ".xlsx": ("a.xlsx", f.xlsx_bytes),
    ".json": ("a.json", lambda: f.json_bytes([{"id": 1, "name": "A"}])),
}


def _tool_ids():
    from app.config import Settings
    from app.services.tool_registry import build_tools

    return [t.id for t in build_tools(Settings(_env_file=None))]


@pytest.mark.parametrize("tool_id", _tool_ids())
def test_each_tool_works_with_the_catalogue_defaults(client, tool_id):
    """Posting exactly what the UI would send (catalogue defaults) must succeed for every tool."""
    tool = next(t for t in client.get("/api/tools").json()["tools"] if t["id"] == tool_id)
    if not tool["available"]:
        pytest.skip(tool["unavailable_reason"])

    data = dict(tool["fixed_values"])
    for option in tool["options"]:
        if option["name"] in data or option.get("source"):
            continue
        value = option["default"]
        if value is None:
            if option["name"] == "ranges":
                value = "1"
            elif option["name"] == "pages":
                value = "1"
            else:
                continue
        data[option["name"]] = ("true" if value else "false") if isinstance(value, bool) else str(value)

    ext = tool["accept"][0]
    name, factory = SAMPLE[ext]
    field = "files" if tool["multiple"] else "file"
    count = max(tool["min_files"], 1)
    files = [(field, (f"{i}{name}", factory(), "application/octet-stream")) for i in range(count)]
    response = client.post(tool["endpoint"], files=files, data=data)
    assert response.status_code == 200, response.text
    body = response.json()
    if tool["output"] == "file":
        assert client.get(body["download_url"]).status_code == 200
