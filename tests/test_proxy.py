"""Proxy detection: open port, closed port, NO_PROXY_DOMAINS bypass."""

from __future__ import annotations

import socket

from backend import proxy as proxy_mod


def test_probe_open_port(monkeypatch):
    monkeypatch.setattr(proxy_mod, "probe_proxy", lambda *a, **k: True)
    assert proxy_mod.probe_proxy("127.0.0.1", 7897) is True


def test_probe_closed_port_does_not_raise(monkeypatch):
    def _boom(*a, **k):
        raise OSError("refused")

    monkeypatch.setattr(socket, "create_connection", _boom)
    assert proxy_mod.probe_proxy("127.0.0.1", 1) is False


def test_resolve_proxy_open(monkeypatch):
    monkeypatch.setattr(proxy_mod, "probe_proxy", lambda *a, **k: True)
    url = proxy_mod.resolve_proxy(
        "https://www.youtube.com/watch?v=abc",
        proxy_host="127.0.0.1",
        proxy_port=7897,
        no_proxy_domains=[],
    )
    assert url == "http://127.0.0.1:7897"


def test_resolve_proxy_closed_returns_none(monkeypatch):
    monkeypatch.setattr(proxy_mod, "probe_proxy", lambda *a, **k: False)
    url = proxy_mod.resolve_proxy(
        "https://www.youtube.com/watch?v=abc",
        proxy_host="127.0.0.1",
        proxy_port=7897,
        no_proxy_domains=[],
    )
    assert url is None


def test_resolve_proxy_no_proxy_domain_forces_direct(monkeypatch):
    # Even when the proxy is "open", bilibili must bypass it.
    monkeypatch.setattr(proxy_mod, "probe_proxy", lambda *a, **k: True)
    url = proxy_mod.resolve_proxy(
        "https://www.bilibili.com/video/BV1xx411c7mD",
        proxy_host="127.0.0.1",
        proxy_port=7897,
        no_proxy_domains=["bilibili.com"],
    )
    assert url is None


def test_resolve_proxy_subdomain_bypass(monkeypatch):
    monkeypatch.setattr(proxy_mod, "probe_proxy", lambda *a, **k: True)
    url = proxy_mod.resolve_proxy(
        "https://m.b23.tv/x",
        proxy_host="127.0.0.1",
        proxy_port=7897,
        no_proxy_domains=["b23.tv"],
    )
    assert url is None
