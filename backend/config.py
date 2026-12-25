"""Configuration loader for the ytdl backend.

Reads settings from `.env` via pydantic-settings. No hardcoded absolute
paths are allowed here; relative paths are resolved against the project
root (the parent of this `backend/` package).
"""

from __future__ import annotations

from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Project root = parent of the backend package directory.
PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Runtime configuration, sourced from environment / `.env`."""

    host: str = "127.0.0.1"
    port: int = 18923

    download_dir: Path = Path("D:/Downloads/ytdl")
    db_path: Path = Path("data/ytdl.db")

    proxy_host: str = "127.0.0.1"
    proxy_port: int = 7897
    no_proxy_domains: list[str] = []

    max_workers: int = 1
    min_free_disk_gb: float = 2.0

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("no_proxy_domains", mode="before")
    @classmethod
    def _split_domains(cls, value: object) -> object:
        if isinstance(value, str):
            return [d.strip().lower() for d in value.split(",") if d.strip()]
        return value

    def resolved_db_path(self) -> Path:
        """Resolve the DB path relative to the project root when relative."""
        path = Path(self.db_path)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        return path

    def resolved_download_dir(self) -> Path:
        """Resolve the download dir relative to the project root when relative."""
        path = Path(self.download_dir)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        return path


_settings: Settings | None = None


def get_settings() -> Settings:
    """Return the process-wide Settings singleton."""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reset_settings(override: dict | None = None) -> Settings:
    """Test hook: rebuild settings, optionally with overrides."""
    global _settings
    if override:
        _settings = Settings(**override)
    else:
        _settings = Settings()
    return _settings
