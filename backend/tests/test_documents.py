from __future__ import annotations

import io
import shutil
import zipfile

import pymupdf
import pytest

from tests import factories as f
from tests.conftest import download, upload

CONVERT = "/api/convert"


def pdf_text(data: bytes) -> str:
    doc = pymupdf.open(stream=data, filetype="pdf")
    try:
        return "\n".join(page.get_text() for page in doc)
    finally:
        doc.close()


# -- TXT -> PDF ----------------------------------------------------------------------------------
def test_txt_to_pdf_keeps_text_and_accents(client):
    response = upload(client, f"{CONVERT}/txt-to-pdf", "notes.txt", "Hello wörld\nSecond line — café".encode())
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["filename"] == "notes.pdf"
    text = pdf_text(download(client, result).content)
    assert "Hello wörld" in text and "Second line — café" in text


def test_txt_to_pdf_paginates_long_text(client):
    body = "\n".join(f"line {i}" for i in range(400)).encode()
    result = upload(client, f"{CONVERT}/txt-to-pdf", "long.txt", body).json()
    assert result["stats"]["pages"] > 1
    assert "line 399" in pdf_text(download(client, result).content)


def test_txt_to_pdf_does_not_interpret_markup(client):
    result = upload(client, f"{CONVERT}/txt-to-pdf", "m.txt", b"<b>bold</b> & <script>alert(1)</script>").json()
    assert "<b>bold</b> & <script>alert(1)</script>" in pdf_text(download(client, result).content)


def test_txt_to_pdf_warns_about_characters_it_cannot_draw(client):
    result = upload(client, f"{CONVERT}/txt-to-pdf", "e.txt", "ok \U0001F642 done".encode()).json()
    assert any("emoji" in note for note in result["notes"])


def test_txt_to_pdf_rejects_non_utf8_with_a_line_number(client):
    response = upload(client, f"{CONVERT}/txt-to-pdf", "latin.txt", b"line one\nline two caf\xe9\n")
    assert response.status_code == 422
    assert "UTF-8" in response.json()["error"]["message"] and "line 2" in response.json()["error"]["message"]


def test_txt_to_pdf_rejects_utf16_files(client):
    response = upload(client, f"{CONVERT}/txt-to-pdf", "u16.txt", "hello".encode("utf-16"))
    assert response.status_code == 422


def test_txt_to_pdf_rejects_whitespace_only(client):
    assert upload(client, f"{CONVERT}/txt-to-pdf", "blank.txt", b"  \n\n \t ").status_code == 422


# -- DOCX -> PDF ---------------------------------------------------------------------------------
needs_libreoffice = pytest.mark.skipif(
    not (shutil.which("soffice") or shutil.which("libreoffice")), reason="LibreOffice is not installed"
)


@needs_libreoffice
def test_docx_to_pdf_with_libreoffice(client):
    response = upload(client, f"{CONVERT}/docx-to-pdf", "letter.docx", f.docx_bytes("Hello from ConvertX"))
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["filename"] == "letter.pdf"
    assert "Hello from ConvertX" in pdf_text(download(client, result).content)


@needs_libreoffice
def test_docx_to_pdf_leaves_no_libreoffice_profile_behind(client):
    from tests.conftest import work_dir_entries

    upload(client, f"{CONVERT}/docx-to-pdf", "letter.docx", f.docx_bytes())
    (workdir,) = work_dir_entries(client)
    assert sorted(p.name for p in workdir.iterdir()) == ["out"]


def test_docx_to_pdf_reports_missing_libreoffice_honestly(make_client, tmp_path):
    client = make_client(libreoffice_path=str(tmp_path / "does-not-exist"))
    tool = next(t for t in client.get("/api/tools").json()["tools"] if t["id"] == "docx-to-pdf")
    assert tool["available"] is False and "LibreOffice" in tool["unavailable_reason"]

    response = upload(client, f"{CONVERT}/docx-to-pdf", "a.docx", f.docx_bytes())
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "tool_unavailable"


@needs_libreoffice
def test_docx_that_is_not_a_word_document_is_rejected(client):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("hello.txt", "just a zip")
    response = upload(client, f"{CONVERT}/docx-to-pdf", "fake.docx", buf.getvalue())
    assert response.status_code == 422
    assert "valid DOCX" in response.json()["error"]["message"]


def test_docx_with_unsafe_zip_paths_is_rejected(client):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../../evil.txt", "x")
    response = upload(client, f"{CONVERT}/docx-to-pdf", "evil.docx", buf.getvalue())
    assert response.status_code in (422, 503)  # 503 only when LibreOffice is absent
    if response.status_code == 422:
        assert "unsafe" in response.json()["error"]["message"]


def test_docx_zip_bomb_is_rejected(make_client):
    client = make_client(max_decompressed_mb=1)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", b"0" * (5 * 1024 * 1024))  # compresses to a few KB
    assert len(buf.getvalue()) < 100_000
    response = upload(client, f"{CONVERT}/docx-to-pdf", "bomb.docx", buf.getvalue())
    assert response.status_code in (422, 503)
    if response.status_code == 422:
        assert "unsafe size" in response.json()["error"]["message"]
