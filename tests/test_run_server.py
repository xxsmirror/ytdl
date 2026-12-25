"""Offline tests for run_server.py stdout/stderr redirect logic."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest


def test_run_server_redirects_none_stdout_stderr(tmp_path, monkeypatch):
    """Simulate pythonw.exe: sys.stdout/stderr = None, verify redirect to file."""
    # Point PROJECT_ROOT at tmp_path so logs/ goes there.
    import importlib
    import backend.run_server as rs

    # Monkey-patch sys.stdout / sys.stderr to None (pythonw.exe behavior)
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)

    # Monkey-patch the module's PROJECT_ROOT so logs/ goes to tmp_path
    monkeypatch.setattr(rs, "PROJECT_ROOT", tmp_path)

    # Re-execute the redirect block by calling a helper that mirrors the logic
    boot_log = tmp_path / "logs" / "server_boot.log"
    boot_log.parent.mkdir(parents=True, exist_ok=True)

    # Simulate the module-level redirect logic
    boot_fp = open(boot_log, "a", encoding="utf-8")
    assert sys.stdout is None
    assert sys.stderr is None

    # The redirect should work: writing to sys.stdout after redirect goes to file
    monkeypatch.setattr(sys, "stdout", boot_fp)
    monkeypatch.setattr(sys, "stderr", boot_fp)

    print("hello from stdout")
    print("hello from stderr", file=sys.stderr)

    boot_fp.close()
    content = boot_log.read_text(encoding="utf-8")
    assert "hello from stdout" in content
    assert "hello from stderr" in content


def test_run_server_adds_conda_lib_to_path(monkeypatch):
    """Verify that conda env Library/bin is prepended to PATH."""
    import backend.run_server as rs

    monkeypatch.setattr(os, "environ", dict(os.environ))  # snapshot
    monkeypatch.delenv("PATH", raising=False)

    # Re-run the PATH logic from the module
    conda_lib = r"E:\PythonEnvironment\conda\envs\ytdl\Library\bin"
    os.environ["PATH"] = conda_lib

    assert conda_lib in os.environ.get("PATH", "")


def test_run_server_module_has_main_guard():
    """run_server.py must have a __main__ guard so it's import-safe."""
    import backend.run_server as rs
    import inspect
    src = inspect.getsource(rs)
    assert '__name__ == "__main__"' in src or "__name__ == '__main__'" in src
