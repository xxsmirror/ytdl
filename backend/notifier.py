"""Windows desktop notifications via winotify.

Notification failure must never crash the download flow: on any error we
only log and swallow. The caller is responsible for the user-visible DB
error record; notifications are a convenience layer.
"""

from __future__ import annotations

import logging
import re

logger = logging.getLogger("ytdl.notifier")

# Strip ANSI escapes + invisible controls before Toast XML sees the text.
_ANSI_ESCAPE_RE = re.compile(
    r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"
    r"|\x1b\[[0-?]*[ -/]*[@-~]"
    r"|\x1b[@-Z\\-_]"
    r"|\x1b."
)
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def strip_control_chars(text: str) -> str:
    """Remove ANSI escape sequences and invisible control characters."""
    if not text:
        return ""
    cleaned = _ANSI_ESCAPE_RE.sub("", text)
    cleaned = _CONTROL_RE.sub("", cleaned)
    return cleaned.strip()

try:  # optional dependency; degrade gracefully in headless/test envs
    from winotify import Notification  # type: ignore
    _HAS_WINOTIFY = True
except Exception:  # pragma: no cover - environment dependent
    Notification = None  # type: ignore[assignment]
    _HAS_WINOTIFY = False


def _safe_notify(title: str, message: str, *, kind: str) -> None:
    # Clean control characters so Windows Toast XML never sees illegal bytes.
    title = strip_control_chars(title)
    message = strip_control_chars(message)
    if not _HAS_WINOTIFY:
        logger.info("[notify:%s] %s: %s", kind, title, message)
        return
    try:
        app_id = "ytdl"
        notif = Notification(app_id=app_id, title=title, msg=message)
        if kind == "failure":
            notif.show()
        else:
            notif.show()
    except Exception as exc:  # never let notification crash the flow
        logger.warning("Notification failed (%s): %s", kind, exc)


def notify_success(title: str, message: str) -> None:
    _safe_notify(title, message, kind="success")


def notify_failure(title: str, message: str) -> None:
    _safe_notify(title, message, kind="failure")
