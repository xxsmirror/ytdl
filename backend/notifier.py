"""Windows desktop notifications via winotify.

Notification failure must never crash the download flow: on any error we
only log and swallow. The caller is responsible for the user-visible DB
error record; notifications are a convenience layer.
"""

from __future__ import annotations

import logging

logger = logging.getLogger("ytdl.notifier")

try:  # optional dependency; degrade gracefully in headless/test envs
    from winotify import Notification  # type: ignore
    _HAS_WINOTIFY = True
except Exception:  # pragma: no cover - environment dependent
    Notification = None  # type: ignore[assignment]
    _HAS_WINOTIFY = False


def _safe_notify(title: str, message: str, *, kind: str) -> None:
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
