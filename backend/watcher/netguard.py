"""SSRF guard: scheme allowlist plus DNS-resolved private-range blocking."""
from __future__ import annotations

import ipaddress
import socket
from typing import Iterable
from urllib.parse import urlsplit


class BlockedTarget(Exception):
    """Raised when a URL must not be fetched."""


def resolve_host(host: str) -> list[str]:
    infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    return sorted({info[4][0].split("%")[0] for info in infos})


def is_blocked_ip(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return True
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    # not is_global covers private, loopback, link-local (incl. 169.254.169.254),
    # CGNAT, multicast, reserved and unspecified ranges.
    return not addr.is_global


def host_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().rstrip(".")


def check_url(url: str, allowlist: Iterable[str] = ()) -> None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise BlockedTarget("only http and https URLs are allowed")
    host = host_of(url)
    if not host:
        raise BlockedTarget("URL has no host")
    if host in {h.lower() for h in allowlist}:
        return
    try:
        ipaddress.ip_address(host)
        addrs = [host]  # an IP literal is checked directly, never through DNS
    except ValueError:
        addrs = None
    if addrs is not None:
        if is_blocked_ip(host):
            raise BlockedTarget(f"{host} is a non-public address")
        return
    try:
        addrs = resolve_host(host)
    except OSError as exc:
        raise BlockedTarget(f"cannot resolve host {host}") from exc
    if not addrs:
        raise BlockedTarget(f"cannot resolve host {host}")
    for addr in addrs:
        if is_blocked_ip(addr):
            raise BlockedTarget(f"{host} resolves to a non-public address ({addr})")
