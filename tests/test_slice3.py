"""Offline tests for Slice 3 multi-site hardening + silent-script backend changes.

Covers:
  - yt-dlp options (noplaylist + format_sort)
  - multi-video produced-file move (all files moved, file_path = first)
  - human-readable speed formatting (downloader + never persist raw float)
  - AUTH_EXPIRED classification for "Sign in to confirm" / "not a bot"
  - error_message always keeps chinese hint + tail (<=180 chars)
  - worker prunes empty tmp dir after failure but keeps .part fragments
"""

from __future__ import annotations

from pathlib import Path

import pytest

from backend import db as db_mod
from backend import downloader
from backend.downloader import DownloadResult, build_options
from backend.worker import TaskWorker


class MultiFakeYDL:
    """yt-dlp stand-in that produces TWO finished videos in one call."""

    def __init__(self, opts):
        self.opts = opts
        self.tmp_dir = Path(opts["outtmpl"]).parent

    def extract_info(self, url, download=True):
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        f1 = self.tmp_dir / "abc.mp4"
        f2 = self.tmp_dir / "def.mp4"
        f1.write_bytes(b"video-one")
        f2.write_bytes(b"video-two")
        return {
            "requested_downloads": [
                {"filepath": str(f1)},
                {"filepath": str(f2)},
            ],
            "title": "Multi Video Post",
        }


class SpeedFakeYDL:
    """Emits a numeric speed so we can assert formatting in the progress sink."""

    def __init__(self, opts):
        self.opts = opts
        self.tmp_dir = Path(opts["outtmpl"]).parent

    def extract_info(self, url, download=True):
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        final = self.tmp_dir / "abc.mp4"
        final.write_bytes(b"full")
        for hook in self.opts.get("progress_hooks", []):
            hook(
                {
                    "status": "downloading",
                    "downloaded_bytes": 100,
                    "total_bytes": 200,
                    "speed": 4404016,  # ~4.2 MB/s
                }
            )
        return {"filepath": str(final), "title": "Speed"}


# ---- yt-dlp options --------------------------------------------------------
def test_build_options_has_concurrent_fragment_downloads(tmp_path):
    opts = build_options(tmp_dir=tmp_path, cookies_path=None, proxy=None)
    assert opts.get("concurrent_fragment_downloads") == 4


def test_build_options_has_noplaylist_and_format_sort(tmp_path):
    opts = build_options(tmp_dir=tmp_path, cookies_path=None, proxy=None)
    assert opts.get("noplaylist") is True
    assert opts.get("format_sort") == ["res", "ext:mp4:m4a"]


# ---- multi-video move ------------------------------------------------------
def test_download_moves_all_videos_and_records_first(tmp_path):
    task = {"id": "taskmulti", "url": "https://x.com/i/9", "title": None}
    result = downloader.download(
        task,
        download_dir=tmp_path,
        cookies_path=None,
        proxy=None,
        ydl_cls=MultiFakeYDL,
    )
    assert result.success is True
    assert result.file_path is not None
    assert result.file_path.name == "abc.mp4"
    assert result.file_path.parent == tmp_path
    assert (tmp_path / "abc.mp4").exists()
    assert (tmp_path / "def.mp4").exists()
    assert not (tmp_path / ".ytdl_tmp" / "taskmulti" / "abc.mp4").exists()
    assert not (tmp_path / ".ytdl_tmp" / "taskmulti" / "def.mp4").exists()


# ---- speed formatting ------------------------------------------------------
def test_format_speed_numeric_bytes_per_sec():
    assert downloader.format_speed(52600) == "51.4 KB/s"
    assert downloader.format_speed(4404016) == "4.2 MB/s"
    assert downloader.format_speed(0) == ""
    assert downloader.format_speed(None) == ""


def test_format_speed_passthrough_string():
    assert downloader.format_speed("4.2MiB/s") == "4.2MiB/s"


def test_progress_hook_formats_speed(tmp_path):
    seen = []
    task = {"id": "tasksp", "url": "https://x.com/i/8", "title": None}
    downloader.download(
        task,
        download_dir=tmp_path,
        cookies_path=None,
        proxy=None,
        on_progress=seen.append,
        ydl_cls=SpeedFakeYDL,
    )
    assert len(seen) == 1
    assert seen[0]["speed_text"] == "4.2 MB/s"


# ---- error classification -------------------------------------------------
def test_sign_in_to_confirm_classified_as_auth_expired():
    code, msg = downloader.translate_error(
        RuntimeError("Sign in to confirm you are not a bot")
    )
    assert code == "AUTH_EXPIRED"
    assert "登录态已过期" in msg


def test_timed_out_classified_as_network():
    code, msg = downloader.translate_error(RuntimeError("request timed out"))
    assert code == "NETWORK"
    assert "网络连接或代理中断" in msg


def test_not_a_bot_classified_as_auth_expired():
    code, _ = downloader.translate_error(RuntimeError("not a bot"))
    assert code == "AUTH_EXPIRED"


def test_error_message_keeps_chinese_hint_and_short_tail():
    exc = RuntimeError("Sign in to confirm you are not a bot")
    code, msg = downloader.translate_error(exc)
    assert code == "AUTH_EXPIRED"
    assert "登录态已过期" in msg
    assert "Sign in to confirm" in msg
    tail = msg.split("｜", 1)[1] if "｜" in msg else ""
    assert len(tail) <= 180


def test_error_message_tail_truncated_to_180():
    long_line = "x" * 500
    code, msg = downloader.translate_error(RuntimeError(long_line))
    assert code == "UNKNOWN"
    tail = msg.split("｜", 1)[1] if "｜" in msg else ""
    assert len(tail) <= 180


# ---- worker: prune empty tmp after failure --------------------------------
def _make_task(tmp_db, url="https://x.com/i/1", domain="x.com"):
    return db_mod.create_task(tmp_db, url=url, domain=domain)


def test_prune_empty_tmp_removes_empty_dir(settings, tmp_db):
    worker = TaskWorker(settings, tmp_db)
    task = _make_task(tmp_db)
    tmp = settings.resolved_download_dir() / ".ytdl_tmp" / task["id"]
    tmp.mkdir(parents=True)
    # No files at all (cookies already burned) -> empty shell dir is removed.
    worker._prune_empty_tmp(task["id"])
    assert not tmp.exists()


def test_prune_keeps_part_fragment(settings, tmp_db):
    worker = TaskWorker(settings, tmp_db)
    task = _make_task(tmp_db)
    tmp = settings.resolved_download_dir() / ".ytdl_tmp" / task["id"]
    tmp.mkdir(parents=True)
    (tmp / "abc.mp4.part").write_bytes(b"partial")
    worker._prune_empty_tmp(task["id"])
    assert tmp.exists()
    assert (tmp / "abc.mp4.part").exists()


def test_failure_prunes_empty_tmp_after_cookies_burned(settings, tmp_db, monkeypatch):
    worker = TaskWorker(settings, tmp_db)
    task = _make_task(tmp_db)
    tmp = settings.resolved_download_dir() / ".ytdl_tmp" / task["id"]
    tmp.mkdir(parents=True)
    cookies = tmp / "cookies.txt"
    cookies.write_text("secret", encoding="utf-8")

    def fake_download(task, *, download_dir, cookies_path, proxy, on_progress=None, **kw):
        if cookies_path is not None and cookies_path.exists():
            cookies_path.unlink()
        return DownloadResult(
            success=False, error_code="NETWORK",
            error_message="网络连接或代理中断，请检查网络/代理后点击断点续传",
            downloaded_bytes=0, total_bytes=0,
        )

    monkeypatch.setattr("backend.downloader.download", fake_download)
    worker._process(task["id"])
    row = db_mod.get_task(tmp_db, task["id"])
    assert row["status"] == "failed"
    assert not cookies.exists()
    assert not tmp.exists()


def test_failure_keeps_part_fragment(settings, tmp_db, monkeypatch):
    worker = TaskWorker(settings, tmp_db)
    task = _make_task(tmp_db)
    tmp = settings.resolved_download_dir() / ".ytdl_tmp" / task["id"]
    tmp.mkdir(parents=True)
    part = tmp / "abc.mp4.part"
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
    assert part.exists()
    assert tmp.exists()

