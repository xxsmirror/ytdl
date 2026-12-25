"""Offline tests for X NSFW cookie diagnostics + error tail extraction fixes.

Covers:
  - translate_error extracts tail from .stderr / .msg when str(exc) is empty
  - _diagnose_cookies logs strictly-redacted info (existence, line count, key flags)
  - _YtDlpDiagLogger flags 'Downloading guest token' as WARNING
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from backend import downloader


# ---- translate_error: tail from .stderr / .msg ------------------------------
class YtDlpError(Exception):
    """Simulates yt-dlp exceptions that carry real error in .stderr or .msg."""

    def __init__(self, msg="", stderr=""):
        super().__init__(msg)
        self.msg = msg
        self.stderr = stderr


def test_translate_error_tail_from_stderr_when_str_empty():
    """When str(exc) is empty but .stderr has the real error, tail uses stderr."""
    exc = YtDlpError(msg="", stderr="ERROR: No video could be found on URL https://x.com/i/1")
    code, msg = downloader.translate_error(exc)
    assert code == "UNAVAILABLE"
    assert "视频已删除" in msg
    assert "No video could be found" in msg
    assert "｜" in msg


def test_translate_error_tail_from_msg_when_both_empty():
    """When str(exc) and .stderr are empty but .msg has the error, tail uses .msg."""
    exc = YtDlpError(msg="No video formats found on URL https://x.com/i/2", stderr="")
    code, msg = downloader.translate_error(exc)
    assert code == "UNAVAILABLE"
    assert "No video formats found" in msg


def test_translate_error_prefers_str_exc_over_stderr():
    """str(exc) takes priority; stderr is fallback only."""
    exc = YtDlpError(
        msg="No video could be found on URL https://x.com/i/3",
        stderr="ERROR: something else entirely",
    )
    code, msg = downloader.translate_error(exc)
    assert "No video could be found" in msg
    # stderr should NOT be the tail since str(exc) has priority
    assert "something else entirely" not in msg


def test_translate_error_unavailable_with_stderr_tail():
    """UNAVAILABLE errors from .stderr still get the original tail appended."""
    exc = YtDlpError(
        msg="",
        stderr="Private video.\nNo video could be found on URL https://x.com/i/4",
    )
    code, msg = downloader.translate_error(exc)
    assert code == "UNAVAILABLE"
    assert "视频已删除" in msg
    assert "No video could be found" in msg


# ---- _diagnose_cookies -----------------------------------------------------
def test_diagnose_cookies_none(caplog):
    with caplog.at_level(logging.INFO, logger="ytdl.downloader"):
        downloader._diagnose_cookies(None)
    assert "cookies file: None" in caplog.text


def test_diagnose_cookies_missing_file(tmp_path, caplog):
    missing = tmp_path / "nope.txt"
    with caplog.at_level(logging.INFO, logger="ytdl.downloader"):
        downloader._diagnose_cookies(missing)
    assert "MISSING" in caplog.text


def test_diagnose_cookies_existing_file(tmp_path, caplog):
    cookies = tmp_path / "cookies.txt"
    cookies.write_text(
        "# Netscape HTTP Cookie File\n"
        ".x.com\tTRUE\t/\tTRUE\t9999999999\tauth_token\tSECRETVALUE\n"
        ".x.com\tTRUE\t/\tTRUE\t9999999999\tct0\tANOTHERSECRET\n",
        encoding="utf-8",
    )
    with caplog.at_level(logging.INFO, logger="ytdl.downloader"):
        downloader._diagnose_cookies(cookies)
    assert "exists=True" in caplog.text
    assert "lines=3" in caplog.text
    assert "has_auth_token=True" in caplog.text
    assert "has_ct0=True" in caplog.text
    # CRITICAL: no cookie value should appear in the log
    assert "SECRETVALUE" not in caplog.text
    assert "ANOTHERSECRET" not in caplog.text


def test_diagnose_cookies_without_auth_token(tmp_path, caplog):
    cookies = tmp_path / "cookies.txt"
    cookies.write_text(
        ".youtube.com\tTRUE\t/\tTRUE\t0\tVISITOR_INFO1st_LID\tabc\n",
        encoding="utf-8",
    )
    with caplog.at_level(logging.INFO, logger="ytdl.downloader"):
        downloader._diagnose_cookies(cookies)
    assert "has_auth_token=False" in caplog.text
    assert "has_ct0=False" in caplog.text


# ---- _YtDlpDiagLogger ------------------------------------------------------
def test_guest_token_logger_flags_warning(caplog):
    logger = downloader._YtDlpDiagLogger()
    with caplog.at_level(logging.WARNING, logger="ytdl.downloader"):
        logger.warning("Downloading guest token for https://x.com")
    assert "GUEST-TOKEN" in caplog.text
    assert "cookies likely ignored" in caplog.text


def test_guest_token_logger_ignores_other_messages(caplog):
    logger = downloader._YtDlpDiagLogger()
    with caplog.at_level(logging.WARNING, logger="ytdl.downloader"):
        logger.warning("Some unrelated warning")
        logger.warning("Downloading video stream")
    # Should NOT log guest-token warning for non-matching messages
    assert "GUEST-TOKEN" not in caplog.text


def test_guest_token_logger_debug_is_silent(caplog):
    logger = downloader._YtDlpDiagLogger()
    with caplog.at_level(logging.DEBUG, logger="ytdl.downloader"):
        logger.debug("Downloading guest token")
    assert "GUEST-TOKEN" not in caplog.text


def test_guest_token_logger_error_logs(caplog):
    logger = downloader._YtDlpDiagLogger()
    with caplog.at_level(logging.ERROR, logger="ytdl.downloader"):
        logger.error("Something went wrong")
    assert "Something went wrong" in caplog.text
