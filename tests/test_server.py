"""HTTP API: health, create, list, retry, delete, id validation."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend import db as db_mod
from backend.server import create_app


@pytest.fixture
def client(settings, tmp_db, monkeypatch):
    # Avoid real downloads / thread execution during API tests.
    monkeypatch.setattr(
        "backend.worker.TaskWorker.enqueue", lambda self, task_id: None
    )
    app = create_app(settings, tmp_db)
    with TestClient(app) as c:
        yield c


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert isinstance(body["proxy_available"], bool)
    assert "yt_dlp_version" in body


def test_create_task_writes_cookies_to_tmp(settings, tmp_db, client):
    cookies = "NETSCAPE_STRING cookies"
    r = client.post("/tasks", json={"url": "https://x.com/i/1", "cookies_txt": cookies})
    assert r.status_code == 201
    task = r.json()
    assert task["status"] == "queued"
    cookies_path = (
        settings.resolved_download_dir() / ".ytdl_tmp" / task["id"] / "cookies.txt"
    )
    assert cookies_path.exists()
    assert cookies_path.read_text(encoding="utf-8") == cookies


def test_list_tasks_and_counts(settings, tmp_db, client):
    client.post("/tasks", json={"url": "https://x.com/a"})
    client.post("/tasks", json={"url": "https://x.com/b"})
    r = client.get("/tasks")
    assert r.status_code == 200
    body = r.json()
    assert len(body["items"]) == 2
    assert body["counts"]["active_count"] == 2


def test_retry_only_failed(settings, tmp_db, client):
    r = client.post("/tasks", json={"url": "https://x.com/a"})
    task_id = r.json()["id"]
    # Not failed yet -> 409
    assert client.post(f"/tasks/{task_id}/retry").status_code == 409
    # Mark failed, then retry works
    db_mod.update_task(tmp_db, task_id, status="failed", error_code="NETWORK")
    r2 = client.post(f"/tasks/{task_id}/retry", json={})
    assert r2.status_code == 200
    assert r2.json()["status"] == "queued"


def test_delete_removes_tmp_and_row(settings, tmp_db, client):
    r = client.post("/tasks", json={"url": "https://x.com/a"})
    task_id = r.json()["id"]
    tmp_dir = settings.resolved_download_dir() / ".ytdl_tmp" / task_id
    tmp_dir.mkdir(parents=True, exist_ok=True)
    (tmp_dir / "abc.mp4.part").write_bytes(b"x")
    # An already-completed official file must survive deletion.
    official = settings.resolved_download_dir() / "keep.mp4"
    official.write_bytes(b"keep")

    r2 = client.delete(f"/tasks/{task_id}")
    assert r2.status_code == 200
    assert not tmp_dir.exists()
    assert official.exists()
    assert db_mod.get_task(tmp_db, task_id) is None


def test_invalid_task_id_rejected(client):
    # Either route-not-found (404) or validation (400/422) — never a 200.
    assert client.delete("/tasks/..%2Fetc").status_code in (400, 404, 422)
    assert client.post("/tasks/bad%20id/retry").status_code in (400, 422)


def test_create_task_requires_url(client):
    assert client.post("/tasks", json={"url": ""}).status_code == 400
