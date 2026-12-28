"""Who sent a request, as far as the API can know behind a reverse proxy."""

import ipaddress
import logging
from urllib.parse import urlsplit

from starlette.requests import Request

from app.core.config import get_settings

logger = logging.getLogger(__name__)

DEFAULT_PORTS = {"http": 80, "https": 443}
_warned_about_proxy = False


def _parse_ip(value: str) -> str | None:
    value = value.strip()
    if value.startswith("["):  # [2001:db8::1]:443
        value = value[1:].partition("]")[0]
    elif value.count(":") == 1:  # 192.0.2.1:443
        value = value.partition(":")[0]
    try:
        address = ipaddress.ip_address(value.partition("%")[0])
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    return str(address)


def client_address(request: Request) -> str:
    """The address of the browser, for login limits and the activity log.

    Behind a proxy, the connection comes from the proxy, and the browser is named in
    X-Forwarded-For. But a client can send this header itself. Every proxy adds the
    address it sees at the end, so only the last entries are reliable, one for each of
    our own proxies. TRUSTED_PROXY_COUNT is their number, and with 0 the header is ignored.
    """
    global _warned_about_proxy

    peer = request.client.host if request.client else "unknown"
    forwarded = ",".join(request.headers.getlist("x-forwarded-for"))
    if not forwarded:
        return peer

    proxy_count = get_settings().trusted_proxy_count
    if proxy_count == 0:
        if not _warned_about_proxy:
            _warned_about_proxy = True
            logger.warning(
                "X-Forwarded-For is ignored because TRUSTED_PROXY_COUNT is 0. Behind a proxy, "
                "all visitors then count as one for the login limit."
            )
        return peer

    entries = forwarded.split(",")
    return _parse_ip(entries[-min(proxy_count, len(entries))]) or peer


def address_group(address: str) -> str:
    """One IPv6 customer usually gets a whole /64, so its addresses count as one."""
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return address
    if parsed.version == 6:
        return str(ipaddress.ip_network((parsed, 64), strict=False))
    return address


def is_https(request: Request) -> bool:
    # The header is believed from anyone: whoever lies gets a cookie that the own browser
    # does not send back over HTTP.
    forwarded = request.headers.get("x-forwarded-proto", "").rpartition(",")[2].strip()
    return request.url.scheme == "https" or forwarded.lower() == "https"


def is_same_origin(request: Request) -> bool | None:
    """Was the request sent by our own pages? None if the client is not a browser.

    Protects the login cookie against CSRF. A foreign page can make the browser send a
    request with the cookie, but it cannot change these two headers.
    """
    origin = request.headers.get("origin")
    allowed = [value for value in get_settings().cors_origins if value != "*"]
    if origin and origin in allowed:
        return True

    # Browsers send Sec-Fetch-Site only over HTTPS and to localhost. In a home network
    # with plain HTTP, Origin has to do.
    fetch_site = request.headers.get("sec-fetch-site")
    if fetch_site:
        return fetch_site == "same-origin"
    if origin is None:
        return None

    try:
        source = urlsplit(origin)
        target = urlsplit(f"//{request.headers.get('host', '')}")
        source_port = source.port or DEFAULT_PORTS.get(source.scheme)
        target_port = target.port
    except ValueError:
        return False

    # Nginx passes on the host without the port ("$host"), so there is nothing to compare.
    same_port = target_port is None or target_port == source_port
    return bool(source.hostname) and source.hostname == target.hostname and same_port
