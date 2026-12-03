from __future__ import annotations

import io
import zipfile

import pymupdf
import pytest
from pypdf import PdfReader

from tests import factories as f
from tests.conftest import download, upload

CONVERT = "/api/convert"


def pdf_files(*contents, field="files"):
    return [(field, (f"doc{i}.pdf", content, "application/pdf")) for i, content in enumerate(contents)]


def page_texts(data: bytes) -> list[str]:
    doc = pymupdf.open(stream=data, filetype="pdf")
    try:
        return [page.get_text().strip() for page in doc]
    finally:
        doc.close()


# -- merge ---------------------------------------------------------------------------------------
def test_merge_combines_pages_in_upload_order(client):
    response = client.post(f"{CONVERT}/pdf/merge", files=pdf_files(f.pdf_bytes(2, "A"), f.pdf_bytes(1, "B")))
    assert response.status_code == 200, response.text
    texts = page_texts(download(client, response.json()).content)
    assert [t.split()[0] + t.split()[1] for t in texts] == ["A1", "A2", "B1"]
    assert response.json()["stats"] == {"files": 2, "pages": 3, "output_size": response.json()["stats"]["output_size"]}


def test_merge_needs_two_files(client):
    response = client.post(f"{CONVERT}/pdf/merge", files=pdf_files(f.pdf_bytes(1)))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_file_count"


def test_merge_names_the_bad_file_when_one_is_corrupt(client):
    response = client.post(f"{CONVERT}/pdf/merge", files=pdf_files(f.pdf_bytes(1), f.corrupt_pdf_bytes()))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_file"


def test_merge_rejects_encrypted_pdf(client):
    response = client.post(f"{CONVERT}/pdf/merge", files=pdf_files(f.pdf_bytes(1), f.encrypted_pdf_bytes()))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "pdf_encrypted"


def test_merge_enforces_page_limit(make_client):
    client = make_client(max_pdf_pages=3)
    response = client.post(f"{CONVERT}/pdf/merge", files=pdf_files(f.pdf_bytes(2), f.pdf_bytes(2)))
    assert response.status_code == 422
    assert "pages" in response.json()["error"]["message"]


# -- split / extract -----------------------------------------------------------------------------
def test_split_by_ranges_returns_zip_with_one_pdf_per_range(client):
    response = upload(client, f"{CONVERT}/pdf/split", "report.pdf", f.pdf_bytes(6),
                      data={"mode": "ranges", "ranges": "1-2, 3, 4-"})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["media_type"] == "application/zip" and result["stats"]["files"] == 3
    archive = zipfile.ZipFile(io.BytesIO(download(client, result).content))
    names = sorted(archive.namelist())
    assert len(names) == 3 and all(n.endswith(".pdf") for n in names)
    counts = [len(PdfReader(io.BytesIO(archive.read(n))).pages) for n in names]
    assert counts == [2, 1, 3]
    assert archive.testzip() is None


def test_split_each_page(client):
    response = upload(client, f"{CONVERT}/pdf/split", "a.pdf", f.pdf_bytes(4), data={"mode": "each_page"})
    assert response.status_code == 200
    assert response.json()["stats"]["files"] == 4


def test_split_single_range_returns_a_pdf_not_a_zip(client):
    response = upload(client, f"{CONVERT}/pdf/split", "a.pdf", f.pdf_bytes(5), data={"mode": "ranges", "ranges": "2-3"})
    result = response.json()
    assert result["media_type"] == "application/pdf"
    assert page_texts(download(client, result).content) == ["Page 2 hello ConvertX", "Page 3 hello ConvertX"]


@pytest.mark.parametrize("ranges,message", [
    ("", "Enter the pages"),
    ("0", "outside"),
    ("9", "outside"),
    ("3-1", "backwards"),
    ("abc", "not a valid"),
    ("1,,2", "not a valid"),
    ("1-2-3", "not a valid"),
])
def test_split_validates_ranges(client, ranges, message):
    response = upload(client, f"{CONVERT}/pdf/split", "a.pdf", f.pdf_bytes(5), data={"mode": "ranges", "ranges": ranges})
    assert response.status_code == 422, response.text
    assert message in response.json()["error"]["message"]


def test_extract_keeps_requested_order_and_allows_open_ended_ranges(client):
    response = upload(client, f"{CONVERT}/pdf/extract", "a.pdf", f.pdf_bytes(5), data={"pages": "4-, 1"})
    assert response.status_code == 200, response.text
    texts = page_texts(download(client, response.json()).content)
    assert [t.split()[1] for t in texts] == ["4", "5", "1"]


# -- inspect -------------------------------------------------------------------------------------
def test_inspect_reports_pages_size_and_text_layer(client):
    response = upload(client, "/api/inspect/pdf", "a.pdf", f.pdf_bytes(3))
    assert response.status_code == 200, response.text
    info = response.json()
    assert info["page_count"] == 3 and info["encrypted"] is False
    assert info["page_size_name"] == "A4" and info["has_text_layer"] is True
    assert info["file_size"] > 0 and info["pdf_version"]


def test_inspect_flags_scanned_pdf_without_text(client):
    info = upload(client, "/api/inspect/pdf", "scan.pdf", f.scanned_pdf_bytes()).json()
    assert info["has_text_layer"] is False
    assert any("OCR" in note for note in info["notes"])


def test_inspect_handles_encrypted_pdf_without_failing(client):
    response = upload(client, "/api/inspect/pdf", "locked.pdf", f.encrypted_pdf_bytes())
    assert response.status_code == 200
    assert response.json()["encrypted"] is True and response.json()["page_count"] is None


def test_inspect_corrupt_pdf_is_422(client):
    response = upload(client, "/api/inspect/pdf", "bad.pdf", f.corrupt_pdf_bytes())
    assert response.status_code == 422


# -- render / compress ---------------------------------------------------------------------------
def test_pdf_to_images_single_page_returns_png(client):
    response = upload(client, f"{CONVERT}/pdf-to-images", "a.pdf", f.pdf_bytes(3), data={"pages": "2", "dpi": "72"})
    assert response.status_code == 200, response.text
    content = download(client, response.json()).content
    assert content[:8] == b"\x89PNG\r\n\x1a\n"
    from PIL import Image

    assert Image.open(io.BytesIO(content)).size == (595, 842)


def test_pdf_to_images_all_pages_returns_zip_of_jpgs(client):
    response = upload(client, f"{CONVERT}/pdf-to-images", "a.pdf", f.pdf_bytes(3),
                      data={"format": "jpg", "dpi": "72", "pages": "all"})
    result = response.json()
    archive = zipfile.ZipFile(io.BytesIO(download(client, result).content))
    assert sorted(archive.namelist()) == ["a-page-1.jpg", "a-page-2.jpg", "a-page-3.jpg"]
    assert any("lossy" in note for note in result["notes"])


def test_pdf_to_images_rejects_page_too_large_for_dpi(make_client):
    client = make_client(max_image_pixels=1_000_000)
    response = upload(client, f"{CONVERT}/pdf-to-images", "a.pdf", f.pdf_bytes(1), data={"dpi": "300"})
    assert response.status_code == 422
    assert "DPI" in response.json()["error"]["message"]


def test_compress_lossless_returns_valid_pdf_with_size_stats(client):
    response = upload(client, f"{CONVERT}/pdf/compress", "a.pdf", f.pdf_bytes(4), data={"level": "lossless"})
    assert response.status_code == 200, response.text
    result = response.json()
    assert {"original_size", "output_size", "reduction_percent"} <= set(result["stats"])
    assert len(page_texts(download(client, result).content)) == 4


def test_compress_never_returns_a_larger_file(client):
    source = f.pdf_bytes(1)
    response = upload(client, f"{CONVERT}/pdf/compress", "a.pdf", source, data={"level": "lossless"})
    result = response.json()
    assert result["size_bytes"] <= len(source)
    assert result["stats"]["reduction_percent"] >= 0


def image_heavy_pdf(pixels: int = 2400) -> bytes:
    """One A4 page holding a photo-like JPEG (smoothed noise) at ~290 DPI, so both recompression
    and downsampling have something to do."""
    import os

    from PIL import Image

    photo = Image.frombytes("RGB", (100, 100), os.urandom(100 * 100 * 3)).resize((pixels, pixels), Image.BICUBIC)
    jpeg = io.BytesIO()
    photo.save(jpeg, "JPEG", quality=95)
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(page.rect, stream=jpeg.getvalue())
    data = doc.tobytes()
    doc.close()
    return data


def test_compress_levels_shrink_image_heavy_pdf_and_are_labelled_lossy(make_client):
    client = make_client(max_upload_mb=4, max_request_mb=8)
    source = image_heavy_pdf()
    assert len(source) > 1024 * 1024  # big enough that compression has real work to do

    sizes = {}
    for level in ("lossless", "balanced", "strong"):
        response = upload(client, f"{CONVERT}/pdf/compress", "photo.pdf", source, data={"level": level})
        assert response.status_code == 200, response.text
        result = response.json()
        sizes[level] = result["size_bytes"]
        output = download(client, result).content
        doc = pymupdf.open(stream=output, filetype="pdf")
        assert doc.page_count == 1 and len(doc[0].get_images()) == 1  # still a valid PDF with its image
        doc.close()
        if level == "lossless":
            assert not any("lossy" in note for note in result["notes"])
        else:
            assert any("lossy" in note for note in result["notes"])

    assert sizes["lossless"] <= len(source)
    assert sizes["balanced"] < sizes["lossless"] * 0.85
    assert sizes["strong"] < sizes["balanced"]
    assert sizes["strong"] < len(source) * 0.4


def test_compressing_an_already_compressed_pdf_returns_it_unchanged_with_a_note(client):
    first = upload(client, f"{CONVERT}/pdf/compress", "a.pdf", f.pdf_bytes(2), data={"level": "lossless"})
    once = download(client, first.json()).content

    second = upload(client, f"{CONVERT}/pdf/compress", "a.pdf", once, data={"level": "lossless"})
    result = second.json()
    assert second.status_code == 200, second.text
    assert result["stats"]["reduction_percent"] == 0.0 and result["size_bytes"] == len(once)
    assert any("already well optimised" in note for note in result["notes"])
    assert download(client, result).content == once  # the original bytes, never a larger file


def test_lossless_compress_reports_a_real_reduction_when_it_finds_one(client):
    source = f.pdf_bytes(4)
    result = upload(client, f"{CONVERT}/pdf/compress", "a.pdf", source, data={"level": "lossless"}).json()
    assert result["size_bytes"] <= len(source)
    expected = round((1 - result["size_bytes"] / len(source)) * 100, 1)
    assert result["stats"]["reduction_percent"] == expected


# -- text / docx export --------------------------------------------------------------------------
def test_pdf_to_text_extracts_text_with_optional_page_markers(client):
    response = upload(client, f"{CONVERT}/pdf-to-text", "a.pdf", f.pdf_bytes(2), data={"page_markers": "true"})
    assert response.status_code == 200, response.text
    text = download(client, response.json()).content.decode("utf-8")
    assert "--- Page 1 ---" in text and "Page 2 hello ConvertX" in text


def test_pdf_to_text_explains_scanned_pdfs(client):
    response = upload(client, f"{CONVERT}/pdf-to-text", "scan.pdf", f.scanned_pdf_bytes())
    assert response.status_code == 422
    assert "OCR" in response.json()["error"]["message"]


def test_pdf_to_word_is_labelled_best_effort_and_produces_a_valid_docx(client):
    response = upload(client, f"{CONVERT}/pdf-to-docx", "a.pdf", f.pdf_bytes(2))
    assert response.status_code == 200, response.text
    result = response.json()
    assert any("Best-effort" in n for n in result["notes"])
    from docx import Document

    paragraphs = [p.text for p in Document(io.BytesIO(download(client, result).content)).paragraphs]
    assert "Page 1 hello ConvertX" in paragraphs and "Page 2 hello ConvertX" in paragraphs


def test_pdf_to_word_on_scan_is_rejected_honestly(client):
    response = upload(client, f"{CONVERT}/pdf-to-docx", "scan.pdf", f.scanned_pdf_bytes())
    assert response.status_code == 422


# -- corrupt / encrypted input across tools ------------------------------------------------------
@pytest.mark.parametrize("path,data", [
    ("/pdf/split", {"mode": "each_page"}),
    ("/pdf/extract", {"pages": "1"}),
    ("/pdf/compress", {"level": "lossless"}),
    ("/pdf-to-images", {}),
    ("/pdf-to-text", {}),
    ("/pdf-to-docx", {}),
])
def test_corrupt_pdf_is_a_clean_422_on_every_pdf_tool(client, path, data):
    response = upload(client, CONVERT + path, "bad.pdf", f.corrupt_pdf_bytes(), data=data)
    assert response.status_code == 422, (path, response.text)
    assert response.json()["error"]["code"] == "invalid_file"
    assert "Traceback" not in response.text


@pytest.mark.parametrize("path,data", [
    ("/pdf/split", {"mode": "each_page"}),
    ("/pdf/extract", {"pages": "1"}),
    ("/pdf/compress", {"level": "lossless"}),
    ("/pdf-to-images", {}),
    ("/pdf-to-text", {}),
])
def test_encrypted_pdf_is_rejected_with_a_specific_code(client, path, data):
    response = upload(client, CONVERT + path, "locked.pdf", f.encrypted_pdf_bytes(), data=data)
    assert response.status_code == 422, (path, response.text)
    assert response.json()["error"]["code"] == "pdf_encrypted"
    assert "password" in response.json()["error"]["message"]
