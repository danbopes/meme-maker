import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit


def parse_url(raw: str | None) -> str | None:
    if not raw:
        return None
    candidate = raw.strip().strip("<>")
    if len(candidate) > 2048 or any(c.isspace() for c in candidate):
        return None
    parts = urlsplit(candidate)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    return candidate


def is_public_ip(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


async def resolves_to_public(url: str) -> bool:
    """yt-dlp's generic extractor fetches whatever it is pointed at, so links into the cluster
    or the host network are refused before it ever runs."""
    host = urlsplit(url).hostname
    if host is None:
        return False
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except socket.gaierror:
        return False
    addresses = {info[4][0] for info in infos}
    return bool(addresses) and all(is_public_ip(a) for a in addresses)
