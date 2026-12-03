"""Download authorization, expiry, single-use deletion and temporary-file cleanup."""

from __future__ import annotations

import time

from tests import factories as f
from tests.conftest import download, upload, work_dir_entries


def convert_png(client):
    response = upload(client, "/api/convert/image", "a.png", f.png_bytes(), data={"target_format": "jpg"})
    assert response.status_code == 200, response.text
    return response.json()


def test_result_describes_the_download_without_exposing_paths(client):
    result = convert_png(client)
    assert result["download_url"] == f"/api/download/{result['conversion_id']}"
    assert len(result["conversion_id"]) == 43  # 256-bit urlsafe token
    assert result["filename"] == "a.jpg" and result["media_type"] == "image/jpeg"
    text = str(result)
    assert "/tmp" not in text and "convertx-" not in text and str(client.app.state.store.root) not in text


def test_download_returns_file_with_safe_headers(client):
    result = convert_png(client)
    response = download(client, result)
    assert response.status_code == 200
    assert response.content[:3] == b"\xff\xd8\xff"
    assert 'attachment; filename="a.jpg"' in response.headers["content-disposition"]
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"


def test_unknown_and_malformed_references_are_404(client):
    assert client.get("/api/download/" + "A" * 43).status_code == 404
    for bad in ("short", "../../etc/passwd", "A" * 200, "%2e%2e%2fsecret"):
        response = client.get(f"/api/download/{bad}")
        assert response.status_code == 404, bad
        assert response.json()["error"]["code"] in {"download_not_found", "not_found"}


def test_reference_cannot_be_guessed_from_another_conversion(client):
    first, second = convert_png(client), convert_png(client)
    assert first["conversion_id"] != second["conversion_id"]
    tweaked = first["conversion_id"][:-1] + ("A" if first["conversion_id"][-1] != "A" else "B")
    assert client.get(f"/api/download/{tweaked}").status_code == 404


def test_download_is_single_use_and_then_reports_gone(client):
    result = convert_png(client)
    assert download(client, result).status_code == 200
    again = download(client, result)
    assert again.status_code == 410
    assert again.json()["error"]["code"] == "download_expired"
    assert work_dir_entries(client) == []  # files removed from disk after the download


def test_keeping_results_after_download_can_be_enabled(make_client):
    client = make_client(delete_after_download=False)
    result = convert_png(client)
    assert download(client, result).status_code == 200
    assert download(client, result).status_code == 200


def test_expired_result_returns_410_and_is_deleted(client):
    result = convert_png(client)
    store = client.app.state.store
    assert len(work_dir_entries(client)) == 1
    real_now = time.time()
    store._clock = lambda: real_now + 16 * 60  # past the 15 minute lifetime
    response = download(client, result)
    assert response.status_code == 410
    assert "expired" in response.json()["error"]["message"]
    assert work_dir_entries(client) == []


def test_purge_expired_removes_only_expired_results(client):
    old, fresh = convert_png(client), convert_png(client)
    store = client.app.state.store
    store._jobs[old["conversion_id"]].expires_at = time.time() - 1
    assert store.purge_expired() == 1
    assert download(client, fresh).status_code == 200
    assert download(client, old).status_code == 410


def test_inputs_are_deleted_as_soon_as_conversion_finishes(client):
    convert_png(client)
    (workdir,) = work_dir_entries(client)
    assert not (workdir / "in").exists()
    assert len(list((workdir / "out").iterdir())) == 1


def test_failed_conversion_leaves_nothing_behind(client):
    response = upload(client, "/api/convert/image", "bad.png", b"\x89PNG\r\n\x1a\n" + b"junk" * 50,
                      data={"target_format": "jpg"})
    assert response.status_code == 422
    assert work_dir_entries(client) == []


def test_rejected_upload_leaves_nothing_behind(client):
    response = upload(client, "/api/convert/image", "evil.exe", b"MZ" + b"\x00" * 100, data={"target_format": "jpg"})
    assert response.status_code == 415
    assert work_dir_entries(client) == []


def test_inspection_stores_nothing(client):
    response = upload(client, "/api/inspect/pdf", "a.pdf", f.pdf_bytes(2))
    assert response.status_code == 200
    assert work_dir_entries(client) == []


def test_shutdown_removes_the_working_root(settings):
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app(settings)) as test_client:
        root = test_client.app.state.store.root
        convert_png(test_client)
        assert root.exists()
    assert not root.exists()


def test_startup_sweeps_only_stale_convertx_directories(tmp_path):
    import os

    from app.services.job_store import JobStore

    base = tmp_path / "base"
    base.mkdir()
    stale, fresh, unrelated = base / "convertx-old", base / "convertx-new", base / "someone-elses-data"
    for directory in (stale, fresh, unrelated):
        directory.mkdir()
        (directory / "file.txt").write_text("x")
    old = time.time() - 2 * 3600
    os.utime(stale, (old, old))
    os.utime(unrelated, (old, old))

    store = JobStore(base, 60)
    try:
        assert not stale.exists()
        assert fresh.exists()
        assert unrelated.exists()  # never touches directories it did not create
    finally:
        store.purge_all()
