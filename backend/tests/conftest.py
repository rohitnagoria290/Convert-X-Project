from __future__ import annotations

import warnings

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

warnings.filterwarnings("ignore", message=".*httpx.*")


def make_settings(tmp_path, **overrides) -> Settings:
    values = dict(
        temp_dir=tmp_path / "work",
        max_upload_mb=1,
        max_request_mb=4,
        rate_limit_per_minute=10_000,
        conversion_timeout_seconds=30,
    )
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as test_client:
        yield test_client


@pytest.fixture
def make_client(tmp_path):
    """Factory for clients with custom settings; all are closed at teardown."""
    clients: list[TestClient] = []

    def factory(**overrides) -> TestClient:
        test_client = TestClient(create_app(make_settings(tmp_path, **overrides)))
        test_client.__enter__()
        clients.append(test_client)
        return test_client

    yield factory
    for test_client in clients:
        test_client.__exit__(None, None, None)


def work_dir_entries(client: TestClient) -> list:
    """Per-job directories currently on disk (the job store root is private to the app)."""
    root = client.app.state.store.root
    return [p for p in root.iterdir()]


def upload(client: TestClient, url: str, name: str, content: bytes, mime: str = "application/octet-stream",
           data: dict | None = None, field: str = "file"):
    return client.post(url, files={field: (name, content, mime)}, data=data or {})


def download(client: TestClient, result: dict):
    return client.get(result["download_url"])
