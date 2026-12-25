"""Local proxy detection.

Performs a fast (200ms) TCP connect probe against the configured proxy
host/port. Domains listed in NO_PROXY_DOMAINS always bypass the proxy and
connect directly, regardless of probe results.
"""

from __future__ import annotations

import socket
from urllib.parse import urlparse

PROBE_TIMEOUT_S = 0.2


def probe_proxy(host: str, port: int, timeout: float = PROBE_TIMEOUT_S) -> bool:
    """Return True if a TCP connection to host:port succeeds within timeout."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def extract_domain(url: str) -> str:
    """Extract the registered host (netloc) from a URL, lower-cased."""
    try:
        netloc = urlparse(url).netloc
    except ValueError:
        netloc = ""
    return netloc.lower()


def resolve_proxy(
    url: str,
    *,
    proxy_host: str,
    proxy_port: int,
    no_proxy_domains: list[str],
    probe: bool = True,
) -> str | None:
    """Decide the proxy URL for a given task URL.

    - Domain in NO_PROXY_DOMAINS -> None (direct).
    - Probe succeeds -> "http://host:port".
    - Probe fails / disabled -> None (direct, no error).
    """
    domain = extract_domain(url)
    no_proxy = [d.lower() for d in no_proxy_domains]

    for banned in no_proxy:
        # match the domain or any of its parent domains
        if domain == banned or domain.endswith("." + banned):
            return None

    if probe and probe_proxy(proxy_host, proxy_port):
        return f"http://{proxy_host}:{proxy_port}"

    return None
