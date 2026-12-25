"""Background task worker.

Responsibilities:
  - start-up recovery of stale `downloading` tasks -> `failed/INTERRUPTED`
  - disk free-space precheck before starting a download
  - proxy resolution per task
  - writing/isolating per-task cookies.txt under `.ytdl_tmp/{id}/`
  - orchestrating downloader.download with DB progress updates
  - on success: move file, clean tmp dir, mark completed
  - on failure: record error code + message, notify, keep `.part` for resume
  - bounded concurrency via a thread pool (default 1)
"""

from __future__ import annotations

import logging
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from . import db, downloader, notifier, proxy as proxy_mod
from .config import Settings

logger = logging.getLogger("ytdl.worker")

GB = 1024 ** 3


class TaskWorker:
    def __init__(self, settings: Settings, db_path: Path, *, start_pool: bool = True):
        self.settings = settings
        self.db_path = db_path
        self.download_dir = settings.resolved_download_dir()
        self._executor = ThreadPoolExecutor(
            max_workers=max(1, settings.max_workers),
            thread_name_prefix="ytdl-worker",
        )
        self._started = start_pool

    # ---- lifecycle -----------------------------------------------------
    def recover(self) -> int:
        """Mark stale downloading tasks as failed/INTERRUPTED at startup."""
        return db.recover_stale(self.db_path)

    def start(self) -> None:
        self._started = True

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)

    # ---- enqueue -------------------------------------------------------
    def enqueue(self, task_id: str) -> None:
        self._executor.submit(self._process, task_id)

    # ---- internals -----------------------------------------------------
    def _disk_free_gb(self, path: Path) -> float:
        try:
            usage = shutil.disk_usage(str(path))
            return usage.free / GB
        except OSError as exc:
            logger.warning("disk_usage failed for %s: %s", path, exc)
            return float("inf")

    def _write_cookies(self, task_id: str, cookies_txt: str | None) -> Path | None:
        """Write cookies to the task tmp dir; return its path (or None)."""
        if not cookies_txt:
            return None
        cookies_path = self.download_dir / ".ytdl_tmp" / task_id / "cookies.txt"
        cookies_path.parent.mkdir(parents=True, exist_ok=True)
        cookies_path.write_text(cookies_txt, encoding="utf-8")
        try:
            cookies_path.chmod(0o600)
        except OSError:
            pass
        return cookies_path

    def _cleanup_tmp(self, task_id: str) -> None:
        tmp_dir = self.download_dir / ".ytdl_tmp" / task_id
        base = (self.download_dir / ".ytdl_tmp").resolve()
        target = tmp_dir.resolve()
        if base not in target.parents and target != base:
            logger.error("Refusing to clean tmp outside .ytdl_tmp: %s", target)
            return
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def _process(self, task_id: str) -> None:
        task = db.get_task(self.db_path, task_id)
        if task is None:
            logger.warning("Task %s not found; skipping", task_id)
            return
        if task["status"] != "queued":
            logger.info("Task %s not queued (status=%s); skipping", task_id, task["status"])
            return

        # 1) claim the task
        db.update_task(
            self.db_path, task_id,
            status="downloading", progress=0.0,
            downloaded_bytes=task.get("downloaded_bytes") or 0,
            error_code=None, error_message=None,
        )

        # 2) disk precheck
        free_gb = self._disk_free_gb(self.download_dir)
        if free_gb < self.settings.min_free_disk_gb:
            db.update_task(
                self.db_path, task_id,
                status="failed", error_code="DISK_FULL",
                error_message="目标磁盘剩余空间不足，请清理空间后重试",
            )
            notifier.notify_failure("下载失败", "目标磁盘剩余空间不足，请清理空间后重试")
            logger.error("Disk full (%.2f GB free) for task %s", free_gb, task_id)
            return

        # 3) resolve proxy
        proxy_url = proxy_mod.resolve_proxy(
            task["url"],
            proxy_host=self.settings.proxy_host,
            proxy_port=self.settings.proxy_port,
            no_proxy_domains=self.settings.no_proxy_domains,
        )

        # 4) write cookies (isolated)
        cookies_path = self._write_cookies(task_id, task.get("_cookies_txt"))

        # 5) run download
        result = downloader.download(
            task,
            download_dir=self.download_dir,
            cookies_path=cookies_path,
            proxy=proxy_url,
            on_progress=self._make_progress_cb(task_id),
        )

        # 6) record outcome
        if result.success and result.file_path is not None:
            self._cleanup_tmp(task_id)
            db.update_task(
                self.db_path, task_id,
                status="completed", progress=100.0,
                file_path=str(result.file_path),
                title=result.title,
                downloaded_bytes=result.downloaded_bytes,
                total_bytes=result.total_bytes,
                error_code=None, error_message=None,
            )
            notifier.notify_success("下载完成", f"已保存：{result.file_path.name}")
        else:
            # Keep .part for resume; downloader already burned cookies.
            progress = (
                round(result.downloaded_bytes / result.total_bytes * 100, 1)
                if result.total_bytes else 0.0
            )
            db.update_task(
                self.db_path, task_id,
                status="failed",
                progress=progress,
                downloaded_bytes=result.downloaded_bytes,
                total_bytes=result.total_bytes,
                error_code=result.error_code,
                error_message=result.error_message,
            )
            notifier.notify_failure("下载失败", result.error_message or "下载失败")

    def _make_progress_cb(self, task_id: str):
        def _cb(data: dict[str, Any]) -> None:
            total = int(data.get("total_bytes") or 0)
            downloaded = int(data.get("downloaded_bytes") or 0)
            progress = round(downloaded / total * 100, 1) if total else 0.0
            db.update_task(
                self.db_path, task_id,
                progress=progress,
                downloaded_bytes=downloaded,
                total_bytes=total,
                speed_text=data.get("speed_text") or None,
                title=data.get("title") or None,
            )
        return _cb

