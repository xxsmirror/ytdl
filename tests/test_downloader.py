"""downloader: sanitize, dedup, error translation, resume, cookie burn."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend import downloader
from backend.downloader import DownloadResult


class FakeYDL:
    """Minimal stand-in for yt_dlp.YoutubeDL."""

    modes: dict[str, str] = {}

    def __init__(self, opts):
        self.opts = opts
        self.tmp_dir = Path(opts["outtmpl"]).parent

    def extract_info(self, url, download=True):
        mode = self.__class__.modes.get("mode", "ok")
        if mode == "fail":
            (self.tmp_dir / "abc.mp4.part").write_bytes(b"partial-bytes")
            raise ConnectionError("connection reset by peer")
        final = self.tmp_dir / "abc.mp4"
        final.write_bytes(b"full-video")
        return {"filepath": str(final), "title": "My Video"}


# ---- filename sanitization ------------------------------------------------
def test_sanitize_strips_illegal_chars():
    assert downloader.sanitize_filename('a\\b:c*d?e"f<g>h|i') == "a b c d e f g h i"


def test_sanitize_truncates_long_name():
    long_name = "x" * 300
    assert len(downloader.sanitize_filename(long_name)) == 100


def test_sanitize_empty_fallback():
    assert downloader.sanitize_filename("") == "ytdl_video"


def test_unique_destination_appends_suffix(tmp_path):
    dest = tmp_path / "out"
    first = downloader.unique_destination(dest, "video", "mp4")
    first.write_bytes(b"x")
    second = downloader.unique_destination(dest, "video", "mp4")
    assert second.name == "video_1.mp4"
    assert second != first


# ---- error translation ----------------------------------------------------
def test_translate_auth_expired():
    code, msg = downloader.translate_error(RuntimeError("HTTP 401 Unauthorized"))
    assert code == "AUTH_EXPIRED"


def test_translate_network():
    code, _ = downloader.translate_error(ConnectionError("socket timeout"))
    assert code == "NETWORK"


def test_translate_unknown():
    code, msg = downloader.translate_error(ValueError("something odd"))
    assert code == "UNKNOWN"
    assert "下载失败" in msg


# ---- download interruption keeps .part + burns cookies --------------------
def test_download_interruption_keeps_part_and_burns_cookies(tmp_path, monkeypatch):
    FakeYDL.modes["mode"] = "fail"
    try:
        cookies = tmp_path / "cookies.txt"
        cookies.write_text("SECRET_COOKIE=1", encoding="utf-8")

        task = {"id": "task123", "url": "https://x.com/i/1", "title": None}
        result = downloader.download(
            task,
            download_dir=tmp_path,
            cookies_path=cookies,
            proxy=None,
            ydl_cls=FakeYDL,
        )
        assert result.success is False
        assert result.error_code == "NETWORK"
        assert result.downloaded_bytes == 0
        # .part preserved for resume
        part = tmp_path / ".ytdl_tmp" / "task123" / "abc.mp4.part"
        assert part.exists()
        # cookies burned
        assert not cookies.exists()
    finally:
        FakeYDL.modes.pop("mode", None)


def test_download_success_moves_and_burns_cookies(tmp_path):
    FakeYDL.modes["mode"] = "ok"
    try:
        cookies = tmp_path / "cookies.txt"
        cookies.write_text("SECRET=1", encoding="utf-8")

        task = {"id": "task456", "url": "https://x.com/i/2", "title": None}
        result = downloader.download(
            task,
            download_dir=tmp_path,
            cookies_path=cookies,
            proxy=None,
            ydl_cls=FakeYDL,
        )
        assert result.success is True
        assert result.file_path is not None
        assert result.file_path.exists()
        assert result.file_path.parent == tmp_path
        assert not cookies.exists()
        # tmp dir cleanup is the worker's job; downloader only moves the file.
        assert not (tmp_path / ".ytdl_tmp" / "task456" / "abc.mp4").exists()
    finally:
        FakeYDL.modes.pop("mode", None)


def test_download_progress_hook(tmp_path):
    FakeYDL.modes["mode"] = "ok"
    try:
        seen = []

        task = {"id": "task789", "url": "https://x.com/i/3", "title": None}
        downloader.download(
            task,
            download_dir=tmp_path,
            cookies_path=None,
            proxy=None,
            on_progress=seen.append,
            ydl_cls=FakeYDL,
        )
        # FakeYDL does not emit progress hooks; ensure no crash and no calls.
        assert seen == []
    finally:
        FakeYDL.modes.pop("mode", None)


# progress hook coverage via a hook-emitting fake
class ProgressFakeYDL(FakeYDL):
    def extract_info(self, url, download=True):
        for hook in self.opts.get("progress_hooks", []):
            hook({"status": "downloading", "downloaded_bytes": 50, "total_bytes": 100, "speed": "1MiB/s"})
        return super().extract_info(url, download)


def test_progress_hook_invokes_sink(tmp_path):
    FakeYDL.modes["mode"] = "ok"
    try:
        seen = []
        task = {"id": "taskp", "url": "https://x.com/i/4", "title": None}
        downloader.download(
            task,
            download_dir=tmp_path,
            cookies_path=None,
            proxy=None,
            on_progress=seen.append,
            ydl_cls=ProgressFakeYDL,
        )
        assert len(seen) == 1
        assert seen[0]["downloaded_bytes"] == 50
        assert seen[0]["total_bytes"] == 100
    finally:
        FakeYDL.modes.pop("mode", None)
