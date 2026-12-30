"""Requests to addresses that users type in."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from typing import Any

import httpx

from app.core.config import get_settings

# Proxy software such as Clash answers every DNS query with an address from this range.
_FAKE_IP = ipaddress.ip_network("198.18.0.0/15")


class PrivateAddressError(ValueError):
    """The address leads into the server's own network."""


class FakeAddressError(PrivateAddressError):
    """The name was answered by proxy software, so where it leads cannot be checked."""


def _is_fake(address: str) -> bool:
    return ipaddress.ip_address(address) in _FAKE_IP


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


async def pin_public_address(url: str) -> tuple[str, dict[str, Any]]:
    """Resolve `url` and return (url with a checked IP, extra httpx request arguments).

    Connecting to the checked IP keeps a DNS answer that changes in between from reaching
    the internal network. TLS is still verified against the original host name.
    """
    parsed = httpx.URL(url)
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            parsed.host, port, type=socket.SOCK_STREAM
        )
    except OSError as exc:
        raise httpx.ConnectError(f"cannot resolve {parsed.host}") from exc
    addresses = [str(info[4][0]) for info in infos]
    if addresses and all(_is_fake(address) for address in addresses):
        if not get_settings().trust_fake_ip_dns:
            raise FakeAddressError(parsed.host)
    elif not addresses or not all(_is_public(address) for address in addresses):
        raise PrivateAddressError(parsed.host)
    pinned = parsed.copy_with(host=addresses[0])
    return str(pinned), {
        "headers": {"Host": parsed.netloc.decode("ascii")},
        "extensions": {"sni_hostname": parsed.host},
    }
