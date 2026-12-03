"""Upload limits, validation, abuse protection, error hygiene and CORS."""

from __future__ import annotations

import threading
import time

import pytest

from app.services import conversion_service, image_service
from app.utils.file_helpers import human_size, safe_filename, safe_stem
from tests import factories as f
from tests.conftest import download, upload, work_dir_entries

IMAGE = "/api/convert/image"


# -- size limits ------------------------------------------------------------------------------------
def test_file_over_the_upload_limit_is_rejected_with_413(client):
    big = f.png_bytes() + b"\x00" * (1024 * 1024 + 10)  # 1 MB limit in the test settings
    response = upload(client, IMAGE, "big.png", big, data={"target_format": "jpg"})
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"
    assert "1 MB" in response.json()["error"]["message"]
    assert work_dir_entries(client) == []


def test_file_exactly_at_the_limit_is_not_rejected_for_size(client):
    # Under the 1 MB cap: fails later as a corrupt image (422), never as 413.
    response = upload(client, IMAGE, "ok.png", f.png_bytes() + b"\x00" * 1000, data={"target_format": "jpg"})
    assert response.status_code != 413


def test_request_body_over_the_total_limit_is_rejected_before_parsing(client):
    payload = b"\x00" * (5 * 1024 * 1024)  # request limit in test settings is 4 MB
    response = upload(client, IMAGE, "x.png", payload, data={"target_format": "jpg"})
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"


def test_chunked_upload_without_content_length_is_cut_off(client):
    def body():
        for _ in range(6):
            yield b"x" * (1024 * 1024)

    response = client.post(IMAGE, content=body(), headers={"content-type": "multipart/form-data; boundary=zzz"})
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"


def test_too_many_files_in_one_request(client):
    files = [("files", (f"{i}.png", f.png_bytes(), "image/png")) for i in range(21)]
    response = client.post("/api/convert/image-to-pdf", files=files)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_file_count"


# -- extension / MIME / signature -------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["evil.exe", "script.py", "page.html", "noextension", "archive.zip",
                                  "a.png.exe", ".png", "image.svg", "doc.doc"])
def test_extensions_outside_the_allowlist_are_rejected(client, name):
    response = upload(client, IMAGE, name, f.png_bytes(), data={"target_format": "jpg"})
    assert response.status_code == 415, name
    assert response.json()["error"]["code"] == "unsupported_file_type"


def test_extension_check_is_case_insensitive(client):
    response = upload(client, IMAGE, "PHOTO.PNG", f.png_bytes(), data={"target_format": "jpg"})
    assert response.status_code == 200


def test_each_tool_only_accepts_its_own_extensions(client):
    assert upload(client, "/api/convert/csv-to-xlsx", "a.png", f.png_bytes()).status_code == 415
    assert upload(client, "/api/convert/pdf/split", "a.docx", f.docx_bytes(), data={"mode": "each_page"}).status_code == 415
    assert upload(client, "/api/convert/csv-to-json", "a.json", b"[]").status_code == 415


def test_mime_type_that_contradicts_the_extension_is_rejected(client):
    response = upload(client, IMAGE, "a.png", f.png_bytes(), mime="text/html", data={"target_format": "jpg"})
    assert response.status_code == 415
    assert "text/html" in response.json()["error"]["message"]


def test_generic_or_browser_quirk_mime_types_are_tolerated(client):
    assert upload(client, IMAGE, "a.png", f.png_bytes(), mime="application/octet-stream",
                  data={"target_format": "jpg"}).status_code == 200
    csv_response = upload(client, "/api/convert/csv-to-json", "a.csv", b"a,b\n1,2\n", mime="application/vnd.ms-excel")
    assert csv_response.status_code == 200


def test_mime_alone_is_never_enough(client):
    response = upload(client, IMAGE, "a.png", b"<html>not an image</html>", mime="image/png",
                      data={"target_format": "jpg"})
    assert response.status_code == 422


def test_empty_file_is_rejected(client):
    response = upload(client, IMAGE, "a.png", b"", data={"target_format": "jpg"})
    assert response.status_code == 422 and "empty" in response.json()["error"]["message"]


def test_renamed_executable_is_rejected_by_signature(client):
    response = upload(client, "/api/convert/pdf-to-text", "report.pdf", b"MZ\x90\x00" + b"\x00" * 200)
    assert response.status_code == 422 and "not a valid PDF" in response.json()["error"]["message"]


def test_binary_file_renamed_to_csv_is_rejected(client):
    response = upload(client, "/api/convert/csv-to-json", "a.csv", f.png_bytes())
    assert response.status_code == 422


# -- filenames --------------------------------------------------------------------------------------------
@pytest.mark.parametrize("original,expected", [
    ("holiday photo.png", "holiday photo"),
    ("../../etc/passwd.png", "passwd"),
    ("..\\..\\windows\\system32\\cmd.png", "cmd"),
    ("a/b/c.png", "c"),
    ('we"ird<>:|?*name.png', "weirdname"),
    ("tab\tand\nnewline.png", "tab and newline"),
    ("null\x00byte.png", "nullbyte"),
    ("...hidden.png", "hidden"),
    ("", "converted"),
    ("   .png", "converted"),
    ("रिपोर्ट 2026.png", "रिपोर्ट 2026"),
    ("x" * 300 + ".png", "x" * 80),
])
def test_safe_stem(original, expected):
    assert safe_stem(original) == expected


def test_safe_filename_never_contains_path_separators():
    for original in ("../x.png", "a\\b.png", "/abs/path.png", "C:\\Users\\me\\p.png"):
        name = safe_filename(original, ".jpg")
        assert "/" not in name and "\\" not in name and not name.startswith(".")
        assert name.endswith(".jpg")


def test_hostile_upload_filename_cannot_escape_and_is_sanitised_in_the_result(client):
    response = upload(client, IMAGE, "../../../tmp/pwned.png", f.png_bytes(), data={"target_format": "jpg"})
    assert response.status_code == 200
    assert response.json()["filename"] == "pwned.jpg"
    disposition = download(client, response.json()).headers["content-disposition"]
    assert ".." not in disposition and "/" not in disposition


def test_server_never_uses_the_client_filename_on_disk(client):
    seen = []
    original = image_service.convert_image

    def spy(ctx, options):
        seen.append(ctx.source.path.name)
        return original(ctx, options)

    image_service.convert_image = spy
    try:
        upload(client, IMAGE, "secret-name.png", f.png_bytes(), data={"target_format": "jpg"})
    finally:
        image_service.convert_image = original
    assert seen and "secret" not in seen[0] and len(seen[0]) == 32 + len(".png")


def test_human_size():
    assert human_size(0) == "0 B" and human_size(1023) == "1023 B"
    assert human_size(1536) == "1.5 KB" and human_size(5 * 1024 * 1024) == "5.0 MB"


# -- rate limiting ------------------------------------------------------------------------------------------
def test_rate_limit_returns_429_with_retry_after_and_spares_health(make_client):
    client = make_client(rate_limit_per_minute=3)
    codes = [upload(client, "/api/inspect/pdf", "a.pdf", f.pdf_bytes(1)).status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]
    limited = upload(client, "/api/inspect/pdf", "a.pdf", f.pdf_bytes(1))
    assert limited.json()["error"]["code"] == "rate_limited" and limited.headers["retry-after"]
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/tools").status_code == 200


def test_rate_limiter_window_slides():
    from app.core.security import RateLimiter
    from app.core.exceptions import RateLimited

    now = [0.0]
    limiter = RateLimiter(2, window_seconds=60, clock=lambda: now[0])
    limiter.check("a"), limiter.check("a")
    with pytest.raises(RateLimited):
        limiter.check("a")
    limiter.check("b")  # other clients are independent
    now[0] = 61
    limiter.check("a")  # window has passed


# -- concurrency, timeouts and error hygiene --------------------------------------------------------------
def test_concurrency_slots_are_released_after_success_and_failure(make_client):
    client = make_client(max_concurrent_conversions=1)
    for _ in range(4):
        assert upload(client, IMAGE, "a.png", f.png_bytes(), data={"target_format": "jpg"}).status_code == 200
    for _ in range(3):
        assert upload(client, IMAGE, "bad.png", b"\x89PNG\r\n\x1a\n" + b"x" * 30,
                      data={"target_format": "jpg"}).status_code == 422
    assert upload(client, IMAGE, "a.png", f.png_bytes(), data={"target_format": "jpg"}).status_code == 200


def test_slow_conversion_times_out_with_504_and_cleans_up_when_it_finishes(client, monkeypatch):
    service = client.app.state.conversions
    service.settings = service.settings.model_copy(update={"conversion_timeout_seconds": 1})
    original = image_service.convert_image

    def slow(ctx, options):
        time.sleep(2)
        return original(ctx, options)

    monkeypatch.setattr(image_service, "convert_image", slow)
    response = upload(client, IMAGE, "a.png", f.png_bytes(), data={"target_format": "jpg"})
    assert response.status_code == 504
    assert response.json()["error"]["code"] == "conversion_timeout"

    deadline = time.time() + 5
    while time.time() < deadline and (work_dir_entries(client) or service._slots._value < 3):
        time.sleep(0.1)
    assert work_dir_entries(client) == []
    assert service._slots._value == 3  # slot returned only after the abandoned thread really ended


def test_server_busy_returns_503_when_all_slots_stay_taken(make_client, monkeypatch):
    client = make_client(max_concurrent_conversions=1)
    monkeypatch.setattr(conversion_service, "QUEUE_WAIT_SECONDS", 0.2)
    original = image_service.convert_image

    def slow(ctx, options):
        time.sleep(1.5)
        return original(ctx, options)

    monkeypatch.setattr(image_service, "convert_image", slow)
    first: dict = {}
    thread = threading.Thread(target=lambda: first.update(
        r=upload(client, IMAGE, "a.png", f.png_bytes(), data={"target_format": "jpg"})))
    thread.start()
    time.sleep(0.5)
    second = upload(client, IMAGE, "b.png", f.png_bytes(), data={"target_format": "jpg"})
    thread.join()
    assert second.status_code == 503 and second.json()["error"]["code"] == "server_busy"
    assert second.headers["retry-after"]
    assert first["r"].status_code == 200


def test_unexpected_library_errors_never_leak_details(client, monkeypatch):
    def explode(ctx, options):
        raise RuntimeError("SECRET-DOCUMENT-CONTENT /home/user/private.txt")

    monkeypatch.setattr(image_service, "convert_image", explode)
    response = upload(client, IMAGE, "a.png", f.png_bytes(), data={"target_format": "jpg"})
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "conversion_failed"
    assert "SECRET" not in response.text and "/home/user" not in response.text
    assert work_dir_entries(client) == []


def test_logs_never_contain_exception_messages(client, monkeypatch, caplog):
    def explode(ctx, options):
        raise RuntimeError("SECRET-DOCUMENT-CONTENT")

    monkeypatch.setattr(image_service, "convert_image", explode)
    with caplog.at_level("DEBUG"):
        upload(client, IMAGE, "private-name.png", f.png_bytes(), data={"target_format": "jpg"})
    assert "SECRET-DOCUMENT-CONTENT" not in caplog.text and "private-name" not in caplog.text
    assert "RuntimeError" in caplog.text  # the type is logged, the message is not


def test_validation_errors_do_not_echo_uploaded_content(client):
    response = upload(client, IMAGE, "a.png", f.png_bytes(), data={"target_format": "SECRET-VALUE"})
    assert response.status_code == 422
    assert "target_format" in response.json()["error"]["details"]["fields"]  # names the field...
    assert "SECRET-VALUE" not in response.text  # ...but never echoes the submitted value


# -- CORS -------------------------------------------------------------------------------------------------
def test_cors_allows_only_configured_origins(make_client):
    client = make_client(allowed_origins="https://app.example.com")
    allowed = client.options("/api/convert/image", headers={
        "Origin": "https://app.example.com", "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type"})
    assert allowed.headers["access-control-allow-origin"] == "https://app.example.com"
    assert "access-control-allow-credentials" not in allowed.headers

    denied = client.options("/api/convert/image", headers={
        "Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in denied.headers


def test_cors_headers_are_present_on_rejections_and_expose_content_disposition(make_client):
    client = make_client(allowed_origins="https://app.example.com")
    headers = {"Origin": "https://app.example.com"}
    rejected = client.post(IMAGE, files={"file": ("a.png", b"x" * (5 * 1024 * 1024), "image/png")},
                           data={"target_format": "jpg"}, headers=headers)
    assert rejected.status_code == 413
    assert rejected.headers["access-control-allow-origin"] == "https://app.example.com"
    ok = upload(client, IMAGE, "a.png", f.png_bytes(), data={"target_format": "jpg"})
    file_response = client.get(ok.json()["download_url"], headers=headers)
    assert "content-disposition" in file_response.headers["access-control-expose-headers"].lower()


def test_origins_setting_accepts_a_comma_separated_string(make_client):
    client = make_client(allowed_origins="https://a.example, https://b.example/")
    assert client.app.state.settings.allowed_origins == ["https://a.example", "https://b.example"]
