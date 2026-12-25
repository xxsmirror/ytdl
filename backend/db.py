"""SQLite task store. Only CRUD + schema here; no download/network logic.

All queries use parameterized placeholders. Connections are short-lived
(open per operation) to keep the worker thread and HTTP layer simple.
"""

from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id              TEXT PRIMARY KEY,
    url             TEXT NOT NULL,
    domain          TEXT,
    title           TEXT,
    status          TEXT NOT NULL,
    progress        REAL NOT NULL DEFAULT 0.0,
    downloaded_bytes INTEGER NOT NULL DEFAULT 0,
    total_bytes     INTEGER NOT NULL DEFAULT 0,
    speed_text      TEXT,
    file_path       TEXT,
    error_code      TEXT,
    error_message   TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
"""

VALID_STATUSES = {"queued", "downloading", "completed", "failed", "cancelled"}


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path) -> None:
    """Create the schema if it does not yet exist."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with _connect(db_path) as conn:
        conn.executescript(SCHEMA)


def new_task_id() -> str:
    """Generate a short, filesystem-safe task id (12 hex chars)."""
    return uuid.uuid4().hex[:12]


def create_task(
    db_path: Path,
    *,
    url: str,
    domain: str | None,
    title: str | None = None,
    cookies_txt: str | None = None,
) -> dict[str, Any]:
    """Insert a new queued task. `cookies_txt` is stored only on disk, never DB."""
    task_id = new_task_id()
    now = _now()
    with _connect(db_path) as conn:
        conn.execute(
            """INSERT INTO tasks
               (id, url, domain, title, status, progress, downloaded_bytes,
                total_bytes, speed_text, file_path, error_code, error_message,
                created_at, updated_at)
               VALUES (?, ?, ?, ?, 'queued', 0.0, 0, 0, NULL, NULL, NULL, NULL, ?, ?)""",
            (task_id, url, domain, title, now, now),
        )
    return get_task(db_path, task_id)  # type: ignore[return-value]


def get_task(db_path: Path, task_id: str) -> dict[str, Any] | None:
    with _connect(db_path) as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return dict(row) if row else None


def list_tasks(db_path: Path, limit: int = 50) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def counts(db_path: Path) -> dict[str, int]:
    with _connect(db_path) as conn:
        active = conn.execute(
            "SELECT COUNT(*) FROM tasks WHERE status IN ('queued','downloading')"
        ).fetchone()[0]
        failed = conn.execute(
            "SELECT COUNT(*) FROM tasks WHERE status = 'failed'"
        ).fetchone()[0]
    return {"active_count": active, "failed_count": failed}


def update_task(db_path: Path, task_id: str, **fields: Any) -> dict[str, Any] | None:
    """Update arbitrary columns of a task. Returns the refreshed row."""
    if not fields:
        return get_task(db_path, task_id)
    cols = ", ".join(f"{k} = ?" for k in fields)
    values = list(fields.values()) + [_now(), task_id]
    with _connect(db_path) as conn:
        cur = conn.execute(
            f"UPDATE tasks SET {cols}, updated_at = ? WHERE id = ?", values
        )
        if cur.rowcount == 0:
            return None
    return get_task(db_path, task_id)


def recover_stale(db_path: Path) -> int:
    """Mark leftover `downloading` tasks as `failed/INTERRUPTED`.

    Called at service startup so no task is stuck forever.
    """
    now = _now()
    with _connect(db_path) as conn:
        cur = conn.execute(
            """UPDATE tasks
               SET status = 'failed',
                   error_code = 'INTERRUPTED',
                   error_message = '后台异常中断，已保留下载进度，可断点续传',
                   updated_at = ?
               WHERE status = 'downloading'""",
            (now,),
        )
        return cur.rowcount


def delete_task(db_path: Path, task_id: str) -> bool:
    """Delete a task row. Returns True if a row was removed."""
    with _connect(db_path) as conn:
        cur = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        return cur.rowcount > 0


def _now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()
