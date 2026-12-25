"""Worker: disk precheck, interruption handling, resume, cleanup, recovery."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from backend import db as db_mod
from backend.downloader import DownloadResult
from backend.worker import TaskWorker


def _make_task(tmp_db, url="https://x.com/i/1", domain="x.com"):
    return db_mod.create_task(tmp_db, url=url, domain=domain)


def test_disk_full_blocks_download(settings, tmp_db, monkeypatch):
    worker = TaskWorker(settings, tmp_db)
    # Force the disk precheck to see insufficient space deterministically.
    monkeypatch.setattr(worker, "_disk_free_gb", lambda path: 0.5)
    task = _make_task(tmp_db)
    worker._process(task["id"])
    row = db_mod.get_task(tmp_db, task["id"])
    assert row["status"] == "failed"
    assert row["error_code"] == "DISK_FULL"


def test_interruption_marks_failed_keeps_part(settings, tmp_db, monkeypatch):
    worker = TaskWorker(settings, tmp_db)
    task = _make_task(tmp_db)

    # Simulate a leftover .part file from a prior partial download.
    part = settings.resolved_download_dir() / ".ytdl_tmp" / task["id"] / "abc.mp4.part"
    part.parent.mkdir(parents=True, exist_ok=True)
    part.write_bytes(b"partial")

    def fake_download(task, *, download_dir, cookies_path, proxy, on_progress=None, **kw):
        return DownloadResult(
            success=False, error_code="NETWORK",
            error_message="网络连接或代理中断，请检查网络/代理后点击断点续传",
            downloaded_bytes=500, total_bytes=1000,
        )

    monkeypatch.setattr("backend.downloader.download", fake_download)
    worker._process(task["id"])

    row = db_mod.get_task(tmp_db, task["id"])
    assert row["status"] == "failed"
    assert row["error_code"] == "NETWORK"
    assert row["downloaded_bytes"] == 500
    # .part preserved for resume
    assert part.exists()
    # Cookie burning is unit-tested in test_downloader; the mocked download
    # here intentionally does not touch cookies.


def test_retry_requeues_and_completes(settings, tmp_db, monkeypatch):
    worker = TaskWorker(settings, tmp_db)
    task = _make_task(tmp_db)

    part = settings.resolved_download_dir() / ".ytdl_tmp" / task["id"] / "abc.mp4.part"
    part.parent.mkdir(parents=True, exist_ok=True)
    part.write_bytes(b"partial")

    fail_then_ok = {"n": 0}

    def fake_download(task, *, download_dir, cookies_path, proxy, on_progress=None, **kw):
        fail_then_ok["n"] += 1
        if fail_then_ok["n"] == 1:
            return DownloadResult(
                success=False, error_code="NETWORK",
                error_message="网络中断", downloaded_bytes=500, total_bytes=1000,
            )
        # Success: downloader would have moved the file into the official dir.
        produced = download_dir / "abc.mp4"
        produced.write_bytes(b"full")
        return DownloadResult(
            success=True, file_path=produced,
            downloaded_bytes=1000, total_bytes=1000, title="Done",
        )

    monkeypatch.setattr("backend.downloader.download", fake_download)
    worker._process(task["id"])
    assert db_mod.get_task(tmp_db, task["id"])["status"] == "failed"

    # User hits retry -> resets to queued, .part intact, re-processed.
    assert part.exists()
    db_mod.update_task(tmp_db, task["id"], status="queued", error_code=None, error_message=None)
    worker._process(task["id"])
    row = db_mod.get_task(tmp_db, task["id"])
    assert row["status"] == "completed"
    assert row["file_path"] and Path(row["file_path"]).exists()


def test_cleanup_tmp_removes_only_task_dir(settings, tmp_db):
    worker = TaskWorker(settings, tmp_db)
    task = _make_task(tmp_db)
    tmp = settings.resolved_download_dir() / ".ytdl_tmp" / task["id"]
    tmp.mkdir(parents=True, exist_ok=True)
    (tmp / "abc.mp4.part").write_bytes(b"x")
    worker._cleanup_tmp(task["id"])
    assert not tmp.exists()
    # official download dir untouched
    assert settings.resolved_download_dir().exists()


def test_startup_recovery(settings, tmp_db):
    worker = TaskWorker(settings, tmp_db)
    task = _make_task(tmp_db)
    db_mod.update_task(tmp_db, task["id"], status="downloading")
    changed = worker.recover()
    assert changed == 1
    row = db_mod.get_task(tmp_db, task["id"])
    assert row["status"] == "failed"
    assert row["error_code"] == "INTERRUPTED"
