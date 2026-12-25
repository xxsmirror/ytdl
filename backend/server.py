"""FastAPI HTTP layer. Binds to 127.0.0.1 only.

Routes:
  GET  /health
  POST /tasks
  GET  /tasks
  POST /tasks/{id}/retry
  DELETE /tasks/{id}
"""

from __future__ import annotations

import logging
import logging.handlers
import re
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from . import db
from .config import PROJECT_ROOT, Settings, get_settings
from .worker import TaskWorker

_TASK_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def setup_logging(log_dir: Path | None = None) -> None:
    """Configure the root logger with a rotating file handler (rule 20).

    Creating the app via `uvicorn backend.server:app` imports this module,
    which triggers logging setup: `logs/ytdl.log` is created automatically,
    capped at 5MB with 2 backups, UTF-8 encoded. Idempotent: re-calling with
    the same target directory is a no-op; a different directory re-configures
    (used by tests to point logging at a tmp dir).
    """
    target_dir = Path(log_dir) if log_dir is not None else (PROJECT_ROOT / "logs")
    target_dir.mkdir(parents=True, exist_ok=True)
    log_file = target_dir / "ytdl.log"

    root = logging.getLogger()
    for handler in root.handlers:
        if (
            isinstance(handler, logging.handlers.RotatingFileHandler)
            and Path(handler.baseFilename).parent == target_dir.resolve()
        ):
            return  # already configured for this directory

    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    file_handler = logging.handlers.RotatingFileHandler(
        log_file, maxBytes=5 * 1024 * 1024, backupCount=2, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    root.addHandler(console_handler)

    root.setLevel(logging.INFO)
    logging.getLogger("ytdl").info("Logging initialized -> %s", log_file)


def _validate_task_id(task_id: str) -> None:
    if not _TASK_ID_RE.match(task_id) or ".." in task_id or "/" in task_id or "\\" in task_id:
        raise HTTPException(status_code=400, detail="非法任务 ID")


class TaskCreate(BaseModel):
    url: str
    cookies_txt: str | None = None
    page_title: str | None = None


class TaskRetry(BaseModel):
    cookies_txt: str | None = None


def _domain_of(url: str) -> str:
    from urllib.parse import urlparse

    try:
        return urlparse(url).netloc.lower()
    except ValueError:
        return ""


def create_app(settings: Settings | None = None, db_path: Path | None = None) -> FastAPI:
    settings = settings or get_settings()
    db_path = db_path or settings.resolved_db_path()
    db.init_db(db_path)

    worker = TaskWorker(settings, db_path)
    # Startup recovery: no task may stay stuck in `downloading`.
    worker.recover()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        worker.start()
        yield
        worker.shutdown()

    app = FastAPI(title="ytdl", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"(chrome-extension|edge-extension)://.*",
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def health() -> dict[str, Any]:
        from . import proxy as proxy_mod

        proxy_ok = proxy_mod.probe_proxy(settings.proxy_host, settings.proxy_port)
        return {
            "status": "ok",
            "yt_dlp_version": _yt_dlp_version(),
            "proxy_available": proxy_ok,
        }

    @app.post("/tasks", status_code=201)
    def create_task(payload: TaskCreate) -> dict[str, Any]:
        if not payload.url:
            raise HTTPException(status_code=400, detail="url 不能为空")
        domain = _domain_of(payload.url)
        task = db.create_task(
            db_path,
            url=payload.url,
            domain=domain,
            title=payload.page_title,
        )
        # Persist cookies ONLY to the isolated tmp dir, never to the DB/logs.
        if payload.cookies_txt:
            cookies_path = (
                settings.resolved_download_dir() / ".ytdl_tmp" / task["id"] / "cookies.txt"
            )
            cookies_path.parent.mkdir(parents=True, exist_ok=True)
            cookies_path.write_text(payload.cookies_txt, encoding="utf-8")
        worker.enqueue(task["id"])
        return task

    @app.get("/tasks")
    def list_tasks() -> dict[str, Any]:
        tasks = db.list_tasks(db_path, limit=50)
        return {"items": tasks, "counts": db.counts(db_path)}

    @app.post("/tasks/{task_id}/retry")
    def retry_task(task_id: str, payload: TaskRetry | None = None) -> dict[str, Any]:
        _validate_task_id(task_id)
        task = db.get_task(db_path, task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="任务不存在")
        if task["status"] != "failed":
            raise HTTPException(status_code=409, detail="仅失败任务可重试")

        cookies_txt = payload.cookies_txt if payload else None
        if cookies_txt:
            cookies_path = (
                settings.resolved_download_dir() / ".ytdl_tmp" / task_id / "cookies.txt"
            )
            cookies_path.parent.mkdir(parents=True, exist_ok=True)
            cookies_path.write_text(cookies_txt, encoding="utf-8")

        # Reset to queued; .part files under .ytdl_tmp/{id}/ are preserved.
        db.update_task(
            db_path, task_id,
            status="queued", error_code=None, error_message=None,
        )
        worker.enqueue(task_id)
        return db.get_task(db_path, task_id)  # type: ignore[return-value]

    @app.delete("/tasks/{task_id}")
    def delete_task(task_id: str) -> dict[str, Any]:
        _validate_task_id(task_id)
        task = db.get_task(db_path, task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="任务不存在")

        # Physically remove only the task tmp dir; never touch official files.
        tmp_dir = settings.resolved_download_dir() / ".ytdl_tmp" / task_id
        base = (settings.resolved_download_dir() / ".ytdl_tmp").resolve()
        target = tmp_dir.resolve()
        if base not in target.parents and target != base:
            raise HTTPException(status_code=400, detail="非法临时目录路径")
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)

        # Remove the DB row.
        db.delete_task(db_path, task_id)
        return {"deleted": task_id}

    return app


def _yt_dlp_version() -> str:
    try:
        import yt_dlp

        return getattr(yt_dlp, "__version__", "unknown")
    except Exception:
        return "unknown"


# Module-level app for `uvicorn backend.server:app`.
# Importing this module configures logging (creates logs/ytdl.log) first.
setup_logging()
app = create_app()
