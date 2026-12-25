"""DB CRUD + startup recovery."""

from __future__ import annotations

from backend import db as db_mod


def test_create_and_get_task(tmp_db):
    task = db_mod.create_task(tmp_db, url="https://x.com/i/123", domain="x.com")
    assert task["id"]
    assert task["status"] == "queued"
    assert task["progress"] == 0.0
    fetched = db_mod.get_task(tmp_db, task["id"])
    assert fetched is not None
    assert fetched["url"] == "https://x.com/i/123"


def test_list_and_counts(tmp_db):
    db_mod.create_task(tmp_db, url="https://x.com/a", domain="x.com")
    db_mod.create_task(tmp_db, url="https://x.com/b", domain="x.com")
    items = db_mod.list_tasks(tmp_db, limit=50)
    assert len(items) == 2
    c = db_mod.counts(tmp_db)
    assert c["active_count"] == 2
    assert c["failed_count"] == 0


def test_update_task_progress(tmp_db):
    task = db_mod.create_task(tmp_db, url="https://x.com/a", domain="x.com")
    db_mod.update_task(
        tmp_db, task["id"],
        status="downloading", progress=42.0, downloaded_bytes=1000, total_bytes=2000,
    )
    row = db_mod.get_task(tmp_db, task["id"])
    assert row["status"] == "downloading"
    assert row["progress"] == 42.0
    assert row["downloaded_bytes"] == 1000


def test_recover_stale_marks_interrupted(tmp_db):
    task = db_mod.create_task(tmp_db, url="https://x.com/a", domain="x.com")
    db_mod.update_task(tmp_db, task["id"], status="downloading")
    changed = db_mod.recover_stale(tmp_db)
    assert changed == 1
    row = db_mod.get_task(tmp_db, task["id"])
    assert row["status"] == "failed"
    assert row["error_code"] == "INTERRUPTED"


def test_recover_stale_leaves_queued_alone(tmp_db):
    task = db_mod.create_task(tmp_db, url="https://x.com/a", domain="x.com")
    changed = db_mod.recover_stale(tmp_db)
    assert changed == 0
    assert db_mod.get_task(tmp_db, task["id"])["status"] == "queued"


def test_delete_task(tmp_db):
    task = db_mod.create_task(tmp_db, url="https://x.com/a", domain="x.com")
    assert db_mod.delete_task(tmp_db, task["id"]) is True
    assert db_mod.get_task(tmp_db, task["id"]) is None
    assert db_mod.delete_task(tmp_db, task["id"]) is False
