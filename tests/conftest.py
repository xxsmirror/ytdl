"""Shared pytest fixtures: isolated tmp download dir + SQLite DB.

All tests run fully offline: yt-dlp, socket probes, disk usage and
notifications are mocked or pointed at tmp paths.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Ensure the project root is importable so `backend.*` resolves.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.config import Settings  # noqa: E402
from backend import db as db_mod  # noqa: E402


@pytest.fixture
def tmp_db(tmp_path: Path) -> Path:
    db_path = tmp_path / "ytdl.db"
    db_mod.init_db(db_path)
    return db_path


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        host="127.0.0.1",
        port=18923,
        download_dir=tmp_path / "downloads",
        db_path=tmp_path / "ytdl.db",
        proxy_host="127.0.0.1",
        proxy_port=7897,
        no_proxy_domains=["bilibili.com", "b23.tv"],
        max_workers=1,
        min_free_disk_gb=2.0,
    )
