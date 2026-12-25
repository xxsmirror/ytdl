"""Offline tests for Slice 1 real-machine fixes.

1. ANSI / control-character cleaning (downloader opts + error_message + notifier).
2. Logging auto-initialization (logs/ytdl.log, RotatingFileHandler 5MB x2, UTF-8).
3. "No video could be found" classified as UNAVAILABLE.
"""

from __future__ import annotations

import logging
import logging.handlers
from pathlib import Path

import pytest

from backend import downloader, notifier
from backend.downloader import build_options


# --- 1. ANSI / control-character cleaning -----------------------------------
def test_build_options_has_no_color(tmp_path):
    opts = build_options(tmp_dir=tmp_path, cookies_path=None, proxy=None)
    assert opts.get("no_color") is True


def test_strip_control_chars_removes_ansi_and_controls():
    dirty = "标题\x1b[31m红色\x1b[0m警告\x00\x1b[38;5;196m!\x1b]0;title\x07 done\x1bK"
    clean = downloader.strip_control_chars(dirty)
    assert "\x1b" not in clean
    assert "\x00" not in clean
    assert "标题红色警告! done" in clean


def test_translate_error_strips_ansi_from_unknown_message():
    exc = ValueError("boom\x1b[31m!\x1b[0m")
    code, msg = downloader.translate_error(exc)
    assert code == "UNKNOWN"
    assert "\x1b" not in msg
    assert "下载失败" in msg
    assert "boom!" in msg


def test_translate_error_strips_ansi_from_stderr():
    class YtdlError(Exception):
        def __init__(self, message, stderr):
            super().__init__(message)
            self.stderr = stderr

    exc = YtdlError("下载失败", "ERROR: \x1b[31mvideo unavailable\x1b[0m\n")
    code, msg = downloader.translate_error(exc)
    assert "\x1b" not in msg


def test_notifier_strips_control_chars():
    dirty = "下载失败\x1b[31m标题\x00"
    clean = notifier.strip_control_chars(dirty)
    assert "\x1b" not in clean
    assert "\x00" not in clean
    assert "下载失败标题" in clean


def test_notify_failure_never_raises_on_winotify_error(monkeypatch):
    class Boom:
        def __init__(self, **kwargs):
            pass

        def show(self):
            raise RuntimeError("toast xml broken")

    monkeypatch.setattr(notifier, "_HAS_WINOTIFY", True)
    monkeypatch.setattr(notifier, "Notification", Boom)
    # Must not raise, even with dirty title/message input.
    notifier.notify_failure("失败\x1b[31m", "原因\x1b[31m标题\x00")


# --- 2. logging auto-initialization ----------------------------------------
def test_setup_logging_creates_rotating_file(tmp_path, monkeypatch):
    import backend.server as server_mod

    log_dir = tmp_path / "logs"
    monkeypatch.setattr(server_mod, "PROJECT_ROOT", tmp_path)
    server_mod.setup_logging()

    log_file = log_dir / "ytdl.log"
    assert log_file.exists()

    # Task failures must land in the file.
    logging.getLogger("ytdl.downloader").error("任务失败: NETWORK 测试")
    assert "任务失败" in log_file.read_text(encoding="utf-8")

    # Notification exceptions must land in the file too.
    logging.getLogger("ytdl.notifier").warning("通知失败: toast broken")
    assert "toast broken" in log_file.read_text(encoding="utf-8")

    # RotatingFileHandler: 5MB cap, 2 backups, UTF-8.
    root = logging.getLogger()
    rfhs = [
        h for h in root.handlers
        if isinstance(h, logging.handlers.RotatingFileHandler)
        and Path(h.baseFilename).parent == log_dir.resolve()
    ]
    assert rfhs, "expected a RotatingFileHandler for the tmp log dir"
    handler = rfhs[0]
    assert handler.maxBytes == 5 * 1024 * 1024
    assert handler.backupCount == 2
    assert handler.encoding == "utf-8"


def test_setup_logging_is_idempotent(tmp_path, monkeypatch):
    import backend.server as server_mod

    monkeypatch.setattr(server_mod, "PROJECT_ROOT", tmp_path)
    server_mod.setup_logging()
    server_mod.setup_logging()  # second call must not duplicate handlers

    root = logging.getLogger()
    rfhs = [
        h for h in root.handlers
        if isinstance(h, logging.handlers.RotatingFileHandler)
        and Path(h.baseFilename).parent == (tmp_path / "logs").resolve()
    ]
    assert len(rfhs) == 1


# --- 3. error classification -------------------------------------------------
def test_no_video_could_be_found_classified_as_unavailable():
    exc = RuntimeError("No video could be found on URL https://x.com/i/1")
    code, msg = downloader.translate_error(exc)
    assert code == "UNAVAILABLE"
    assert "视频已删除" in msg


def test_no_video_formats_found_classified_as_unavailable():
    exc = RuntimeError("No video formats found on URL https://x.com/i/1")
    code, _ = downloader.translate_error(exc)
    assert code == "UNAVAILABLE"
