"""Minimal silent server entry point for pythonw.exe (no console).

pythonw.exe sets sys.stdout / sys.stderr to None, which causes uvicorn's
isatty() calls and logging to crash. This module redirects them to
logs/server_boot.log before importing uvicorn, and adds the Conda env's
Library/bin to PATH so ffmpeg is always found.
"""

from __future__ import annotations

import os
import sys
import logging
import traceback
from pathlib import Path

# --- Resolve project root (parent of backend/) -----------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# --- Redirect stdout/stderr to a boot log when running under pythonw.exe -----
_log_dir = PROJECT_ROOT / "logs"
_log_dir.mkdir(parents=True, exist_ok=True)
_boot_log = _log_dir / "server_boot.log"

if sys.stdout is None or sys.stderr is None:
    _boot_fp = open(_boot_log, "a", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = _boot_fp
    if sys.stderr is None:
        sys.stderr = _boot_fp

# --- Ensure ffmpeg / conda DLLs are on PATH ---------------------------------
_CONDA_LIB = r"E:\PythonEnvironment\conda\envs\ytdl\Library\bin"
if _CONDA_LIB not in os.environ.get("PATH", ""):
    os.environ["PATH"] = _CONDA_LIB + os.pathsep + os.environ.get("PATH", "")


def main() -> None:
    """Start uvicorn with the app from backend.server:app."""
    import uvicorn

    host = os.environ.get("YTDL_HOST", "127.0.0.1")
    port = int(os.environ.get("YTDL_PORT", "18923"))

    uvicorn.run(
        "backend.server:app",
        host=host,
        port=port,
        use_colors=False,
        log_config=None,  # let our own logging config handle formatting
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # Never silently crash — write the traceback to the boot log.
        logging.getLogger("ytdl.boot").critical("Server boot failed:\n%s", traceback.format_exc())
        raise
