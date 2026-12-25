"""yt-dlp isolation layer.

This is the ONLY file allowed to `import yt_dlp`. It is responsible for:
  - assembling download options (resume, retries, format, tmp dir, proxy, cookies)
  - progress callback plumbing
  - error classification into human-readable (error_code, message)
  - filename sanitization + collision-safe final placement
  - burning the per-task cookies.txt in a `finally` block (never persisted)

Download intermediate files (`.part`, fragments) live under
`{download_dir}/.ytdl_tmp/{task_id}/`. The final merged file is only moved
into the official download directory after a fully successful download.
"""

from __future__ import annotations

import logging
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import yt_dlp

logger = logging.getLogger("ytdl.downloader")

# Windows-illegal characters plus control chars / newlines.
_ILLEGAL_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
_WS_RE = re.compile(r"\s+")

# ANSI escape sequences (OSC / CSI / 2-char / stray ESC) + invisible controls.
_ANSI_ESCAPE_RE = re.compile(
    r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"  # OSC: ESC ] ... BEL or ESC \
    r"|\x1b\[[0-?]*[ -/]*[@-~]"           # CSI: ESC [ ... final byte
    r"|\x1b[@-Z\\-_]"                      # 2-char escapes (ESC M etc.)
    r"|\x1b."                              # any other ESC + one char
)
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def strip_control_chars(text: str) -> str:
    """Remove ANSI escape sequences and invisible control characters."""
    if not text:
        return ""
    cleaned = _ANSI_ESCAPE_RE.sub("", text)
    cleaned = _CONTROL_RE.sub("", cleaned)
    return cleaned.strip()

# Keyword -> (error_code, chinese message)
_ERROR_RULES: list[tuple[str, str, str]] = [
    ("401", "AUTH_EXPIRED", "登录态已过期或需要登录，请刷新原网页后点击断点续传"),
    ("403", "AUTH_EXPIRED", "登录态已过期或需要登录，请刷新原网页后点击断点续传"),
    ("login required", "AUTH_EXPIRED", "登录态已过期或需要登录，请刷新原网页后点击断点续传"),
    ("sign in", "AUTH_EXPIRED", "登录态已过期或需要登录，请刷新原网页后点击断点续传"),
    ("sign in to confirm", "AUTH_EXPIRED", "登录态已过期或需要登录，请刷新原网页后点击断点续传"),
    ("not a bot", "AUTH_EXPIRED", "登录态已过期或需要登录，请刷新原网页后点击断点续传"),
    ("confirm you are human", "AUTH_EXPIRED", "登录态已过期或需要登录，请刷新原网页后点击断点续传"),
    ("timeout", "NETWORK", "网络连接或代理中断，请检查网络/代理后点击断点续传"),
    ("timed out", "NETWORK", "网络连接或代理中断，请检查网络/代理后点击断点续传"),
    ("connection", "NETWORK", "网络连接或代理中断，请检查网络/代理后点击断点续传"),
    ("proxy", "NETWORK", "网络连接或代理中断，请检查网络/代理后点击断点续传"),
    ("reset", "NETWORK", "网络连接或代理中断，请检查网络/代理后点击断点续传"),
    ("no space left", "DISK_FULL", "目标磁盘剩余空间不足，请清理空间后重试"),
    ("private", "UNAVAILABLE", "视频已删除、私密或暂不支持该链接"),
    ("deleted", "UNAVAILABLE", "视频已删除、私密或暂不支持该链接"),
    ("404", "UNAVAILABLE", "视频已删除、私密或暂不支持该链接"),
    ("unsupported url", "UNAVAILABLE", "视频已删除、私密或暂不支持该链接"),
    ("no video could be found", "UNAVAILABLE", "视频已删除、私密或暂不支持该链接"),
    ("no video formats found", "UNAVAILABLE", "视频已删除、私密或暂不支持该链接"),
]


@dataclass
class DownloadResult:
    success: bool
    file_path: Path | None = None
    error_code: str | None = None
    error_message: str | None = None
    downloaded_bytes: int = 0
    total_bytes: int = 0
    title: str | None = None


ProgressSink = Callable[[dict[str, Any]], None]


def sanitize_filename(name: str) -> str:
    """Strip Windows-illegal chars, collapse whitespace, cap stem at 100 chars."""
    if not name:
        return "ytdl_video"
    cleaned = _ILLEGAL_RE.sub(" ", name)
    cleaned = _WS_RE.sub(" ", cleaned).strip()
    if len(cleaned) > 100:
        cleaned = cleaned[:100].rstrip()
    return cleaned or "ytdl_video"


def unique_destination(dest_dir: Path, stem: str, ext: str) -> Path:
    """Return a non-colliding `dest_dir/stem.ext` (appends _1, _2 ...)."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    base = f"{stem}.{ext.lstrip('.')}"
    candidate = dest_dir / base
    if not candidate.exists():
        return candidate
    n = 1
    while True:
        candidate = dest_dir / f"{stem}_{n}.{ext.lstrip('.')}"
        if not candidate.exists():
            return candidate
        n += 1


def translate_error(exc: BaseException) -> tuple[str, str]:
    """Map an exception to (error_code, chinese_message).

    ANSI escape sequences and invisible control characters are stripped
    before the message is built so notifications never carry dirty bytes.
    The message always keeps the concise chinese hint plus the truncated
    original error tail (<=180 chars), regardless of error_code.
    """
    text = strip_control_chars(f"{type(exc).__name__}: {exc}").lower()
    stderr = getattr(exc, "stderr", "") or ""
    if isinstance(stderr, str):
        text = f"{text} {strip_control_chars(stderr).lower()}"

    code, message = "UNKNOWN", "下载失败，请查看错误详情"
    for keyword, c, msg in _ERROR_RULES:
        if keyword in text:
            code, message = c, msg
            break

    # Build tail from the most informative source available.
    # yt-dlp exceptions often put the real error in .stderr or .msg,
    # not in str(exc) — so check all three.
    tail_sources: list[str] = [str(exc)]
    if isinstance(stderr, str) and stderr.strip():
        tail_sources.append(stderr.strip())
    msg_attr = getattr(exc, "msg", "")
    if isinstance(msg_attr, str) and msg_attr.strip():
        tail_sources.append(msg_attr.strip())

    tail = ""
    for src in tail_sources:
        lines = src.splitlines()
        if lines:
            candidate = strip_control_chars(lines[-1])[:180]
            if candidate:
                tail = candidate
                break
    if tail:
        message = f"{message}｜{tail}"
    return code, message


def format_speed(speed: Any) -> str:
    """Normalize a download speed into a human-readable string (e.g. 4.2 MB/s).

    Accepts either a numeric bytes/sec value or an already-formatted string
    from yt-dlp. Never returns a raw float to be persisted.
    """
    if not speed:
        return ""
    if isinstance(speed, (int, float)):
        units = ["B/s", "KB/s", "MB/s", "GB/s"]
        value = float(speed)
        idx = 0
        while value >= 1024 and idx < len(units) - 1:
            value /= 1024
            idx += 1
        return f"{value:.1f} {units[idx]}"
    return str(speed).strip()


def build_options(
    *,
    tmp_dir: Path,
    cookies_path: Path | None,
    proxy: str | None,
) -> dict[str, Any]:
    """Assemble the yt-dlp option dict for a single task."""
    outtmpl = str(tmp_dir / "%(uploader_id,channel,extractor)s_%(id)s.%(ext)s")
    opts: dict[str, Any] = {
        "format": "bv*+ba/b",
        "merge_output_format": "mp4",
        "outtmpl": outtmpl,
        "restrictfilenames": True,
        "continuedl": True,
        "retries": 5,
        "fragment_retries": 10,
        "concurrent_fragment_downloads": 4,
        "socket_timeout": 30,
        "nopart": False,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,
        "no_color": True,
        "format_sort": ["res", "ext:mp4:m4a"],
    }
    if cookies_path is not None:
        opts["cookiefile"] = str(cookies_path)
    if proxy:
        opts["proxy"] = proxy
    return opts


def _burn_cookies(cookies_path: Path | None) -> None:
    """Delete the per-task cookies file if it exists. Never raises."""
    if cookies_path is None:
        return
    try:
        if cookies_path.exists():
            cookies_path.unlink()
            logger.info("Burned cookies file: %s", cookies_path)
    except OSError as exc:
        logger.warning("Failed to burn cookies file %s: %s", cookies_path, exc)


def _collect_produced(tmp_dir: Path, info: Any) -> list[Path]:
    """Return all final merged files produced under tmp_dir (excluding .part/cookies).

    Handles multi-video posts (a single tweet/post yielding several finished
    videos) by scanning both the yt-dlp info dict and the tmp directory.
    """
    produced: list[Path] = []
    seen: set[Path] = set()

    def _add(path: Any) -> None:
        if not path:
            return
        p = Path(path)
        if p.exists() and p not in seen:
            seen.add(p)
            produced.append(p)

    if isinstance(info, dict):
        downloads = info.get("requested_downloads")
        if isinstance(downloads, list):
            for d in downloads:
                if isinstance(d, dict):
                    _add(d.get("filepath"))
        _add(info.get("filepath"))

    if not produced:
        # Fallback: any finished file in tmp_dir that is not a .part fragment or
        # the per-task cookies.txt.
        for p in sorted(tmp_dir.iterdir()):
            if (
                p.is_file()
                and p.suffix.lower() != ".part"
                and p.name != "cookies.txt"
            ):
                produced.append(p)
    return produced


def _diagnose_cookies(cookies_path: Path | None) -> None:
    """Log strictly-redacted cookie diagnostics (never prints cookie values).

    Only records: file existence, total line count, and boolean flags for
    whether the file contains the 'auth_token' and 'ct0' key names.
    """
    if cookies_path is None:
        logger.info("[cookie-diag] cookies file: None")
        return
    if not cookies_path.exists():
        logger.info("[cookie-diag] cookies file: MISSING at %s", cookies_path)
        return
    try:
        content = cookies_path.read_text(encoding="utf-8")
    except OSError as exc:
        logger.warning("[cookie-diag] cannot read cookies file: %s", exc)
        return
    lines = content.splitlines()
    has_auth_token = "auth_token" in content
    has_ct0 = "ct0" in content
    logger.info(
        "[cookie-diag] cookies file: exists=True lines=%d has_auth_token=%s has_ct0=%s",
        len(lines), has_auth_token, has_ct0,
    )


class _YtDlpDiagLogger:
    """Lightweight yt-dlp logger that flags guest-token fallback (cookies ignored).

    yt-dlp calls logger.debug/warning/error(msg). We only act on
    'Downloading guest token' — a clear signal that yt-dlp fell back to
    guest mode because it didn't find valid auth cookies.
    """

    def debug(self, msg: str) -> None:
        pass

    def warning(self, msg: str) -> None:
        if "downloading guest token" in msg.lower():
            logger.warning(
                "[yt-dlp] GUEST-TOKEN fallback detected — cookies likely ignored: %s",
                msg,
            )

    def error(self, msg: str) -> None:
        logger.error("[yt-dlp] %s", msg)


def download(
    task: dict[str, Any],
    *,
    download_dir: Path,
    cookies_path: Path | None,
    proxy: str | None,
    on_progress: ProgressSink | None = None,
    ydl_cls: type[yt_dlp.YoutubeDL] | None = None,
) -> DownloadResult:
    """Run a single yt-dlp download.

    `cookies_path` is always burned in the `finally` block. On failure the
    `.part` files remain under `.ytdl_tmp/{task_id}/` for resume.
    """
    task_id = task["id"]
    tmp_dir = download_dir / ".ytdl_tmp" / task_id
    tmp_dir.mkdir(parents=True, exist_ok=True)

    opts = build_options(tmp_dir=tmp_dir, cookies_path=cookies_path, proxy=proxy)

    # Strictly-redacted cookie diagnostics (never prints cookie values).
    _diagnose_cookies(cookies_path)

    # Lightweight yt-dlp logger: flags guest-token fallback (cookies ignored).
    opts["logger"] = _YtDlpDiagLogger()

    progress_state = {"downloaded": 0, "total": 0, "speed": "", "title": task.get("title")}

    def _hook(d: dict[str, Any]) -> None:
        if d.get("status") == "downloading":
            downloaded = int(d.get("downloaded_bytes") or 0)
            total = int(d.get("total_bytes") or 0) or None
            speed = d.get("speed") or ""
            if total is not None:
                progress_state["total"] = total
            progress_state["downloaded"] = downloaded
            progress_state["speed"] = speed
            if d.get("filename"):
                progress_state["title"] = Path(d["filename"]).stem
            if on_progress is not None:
                on_progress(
                    {
                        "downloaded_bytes": downloaded,
                        "total_bytes": progress_state["total"],
                        "speed_text": format_speed(speed),
                        "title": progress_state["title"],
                    }
                )

    opts["progress_hooks"] = [_hook]

    cls = ydl_cls or yt_dlp.YoutubeDL
    ydl = cls(opts)
    try:
        try:
            info = ydl.extract_info(task["url"], download=True)
        except Exception as exc:
            code, message = translate_error(exc)
            logger.error("Download failed for %s: [%s] %s", task_id, code, exc)
            return DownloadResult(
                success=False,
                error_code=code,
                error_message=message,
                downloaded_bytes=progress_state["downloaded"],
                total_bytes=progress_state["total"],
            )

        produced = _collect_produced(tmp_dir, info)
        if not produced:
            code, message = translate_error(RuntimeError("未找到下载产物文件"))
            return DownloadResult(
                success=False,
                error_code=code,
                error_message=message,
                downloaded_bytes=progress_state["downloaded"],
                total_bytes=progress_state["total"],
            )

        # Multi-video support: move every finished file with collision-safe naming.
        moved: list[Path] = []
        for src in produced:
            stem = sanitize_filename(src.stem)
            ext = src.suffix.lstrip(".") or "mp4"
            final = unique_destination(download_dir, stem, ext)
            shutil.move(str(src), str(final))
            moved.append(final)

        title = info.get("title") if isinstance(info, dict) else None
        return DownloadResult(
            success=True,
            file_path=moved[0],
            downloaded_bytes=progress_state["downloaded"],
            total_bytes=progress_state["total"],
            title=title,
        )
    finally:
        _burn_cookies(cookies_path)

