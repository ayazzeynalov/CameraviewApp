"""Camera addresses: what they may look like and where they may lead.

The server connects to these addresses itself. Without checks, somebody with a login could
use it to reach the server's own ports or the metadata service of a cloud (SSRF). Private
networks stay allowed, because that is where home cameras are.
"""

import ipaddress
import re
import socket
from urllib.parse import SplitResult, urlsplit

SOURCE_TYPE_RTSP = "rtsp"
SOURCE_TYPE_HLS = "hls"
SOURCE_TYPE_UNKNOWN = "unknown"

MAX_ADDRESS_LENGTH = 2048
DEFAULT_PORTS = {"rtsp": 554, "rtsps": 322, "http": 80, "https": 443}

# Loopback, link-local, multicast and similar ranges are recognised by the ipaddress
# module. These are missing there or look like ordinary addresses.
_BLOCKED_NETWORKS = [
    ipaddress.ip_network(network)
    for network in (
        "0.0.0.0/8",  # "this network", reaches the host itself on some systems
        "100.100.100.200/32",  # metadata service of Alibaba Cloud
        "168.63.129.16/32",  # internal services of Azure
        "fd00:ec2::254/128",  # metadata service of AWS over IPv6
    )
]
_NAT64_NETWORK = ipaddress.ip_network("64:ff9b::/96")

# The characters of RFC 3986. A browser, Python, ffmpeg and MediaMTX could read others
# differently, and then the checked host would not be the one that gets contacted.
_ADDRESS_CHARACTERS = re.compile(r"[A-Za-z0-9\-._~:/?\[\]@!$&'()*+,;=%]+")
# A "%" that encodes nothing, or that hides a control character such as a line break.
_BAD_ENCODING = re.compile(r"%(?![0-9A-Fa-f]{2})|%[01][0-9A-Fa-f]|%7[Ff]")
_HOST_LABEL = re.compile(r"(?!-)[A-Za-z0-9_-]{1,63}(?<!-)")
_SECRET_IN_PATH = re.compile(r"((?:password|passwd|pass|pwd|token|key)=).*", re.IGNORECASE)


class BlockedAddressError(ValueError):
    """The address leads to a place where no camera can be."""

    def __init__(self) -> None:
        super().__init__("this address is not allowed for a camera")


def is_blocked_ip(value: str) -> bool:
    ip = ipaddress.ip_address(value.partition("%")[0])
    if isinstance(ip, ipaddress.IPv6Address):
        # IPv6 can carry an IPv4 address, for example ::ffff:127.0.0.1.
        inner = ip.ipv4_mapped or ip.sixtofour
        if ip in _NAT64_NETWORK:
            inner = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if inner:
            return is_blocked_ip(str(inner))

    return (
        ip.is_loopback
        or ip.is_link_local
        or ip.is_unspecified
        or ip.is_multicast
        or ip.is_reserved
        or any(ip in network for network in _BLOCKED_NETWORKS if network.version == ip.version)
    )


def _is_blocked_host(host: str) -> bool:
    """Checks only what is visible in the name itself, without asking DNS."""
    name = host.lower().rstrip(".")
    if name == "localhost" or name.endswith(".localhost"):
        return True
    try:
        return is_blocked_ip(name)
    except ValueError:
        return False


def validate_host(host: str) -> str:
    """For new input. Accepts IP addresses and host names."""
    name = host.removesuffix(".")
    labels = name.split(".")
    try:
        ipaddress.ip_address(name)
    except ValueError:
        # Systems read numbers like 127.1, 2130706433 or 0x7f.1 as IPv4 addresses too.
        looks_like_number = re.fullmatch(r"\d+|0[xX][0-9a-fA-F]*", labels[-1])
        if looks_like_number or len(name) > 253 or not all(map(_HOST_LABEL.fullmatch, labels)):
            raise ValueError("the host must be a name or an IP address") from None

    if _is_blocked_host(host):
        raise BlockedAddressError()
    return host


def validate_source_url(value: str) -> str:
    """For new input. Stored addresses are only checked when they are used."""
    address = value.strip()
    if len(address) > MAX_ADDRESS_LENGTH:
        raise ValueError(f"the address is longer than {MAX_ADDRESS_LENGTH} characters")
    if not _ADDRESS_CHARACTERS.fullmatch(address) or _BAD_ENCODING.search(address):
        raise ValueError(
            "special characters in the address must be percent-encoded, for example %23 for #"
        )

    # Messages must not repeat the address, because it can contain a password.
    try:
        parts = urlsplit(address)
        host, port = parts.hostname, parts.port
    except ValueError:
        host, port = None, None
    if not host or port == 0 or parts.netloc.endswith(":") or _has_misplaced_login(parts):
        raise ValueError(
            "host or port is not valid. Special characters in the password must be "
            "percent-encoded, for example %2F for /"
        )
    if _source_type(parts) == SOURCE_TYPE_UNKNOWN:
        raise ValueError("use rtsp://, rtsps:// or an http(s):// address that ends in .m3u8")

    validate_host(host)
    # MediaMTX knows the schemes only in lower case.
    return parts.scheme + address[len(parts.scheme) :]


def _has_misplaced_login(parts: SplitResult) -> bool:
    # In rtsp://user:pa/ss@camera/, the host would be "user" and the password in the path.
    return "@" in parts.path + parts.query + parts.fragment and "@" not in parts.netloc


def _source_type(parts: SplitResult) -> str:
    if parts.scheme in {"rtsp", "rtsps"}:
        return SOURCE_TYPE_RTSP
    if parts.scheme in {"http", "https"} and parts.path.lower().endswith(".m3u8"):
        return SOURCE_TYPE_HLS
    return SOURCE_TYPE_UNKNOWN


def split_source_url(source_url: str) -> tuple[SplitResult, str, int]:
    """Returns the parts, the host and the port. Raises ValueError for a broken address."""
    try:
        parts = urlsplit(source_url)
        host = parts.hostname
        port = parts.port or DEFAULT_PORTS.get(parts.scheme)
    except ValueError:
        # The original message can contain a part of the password.
        raise ValueError("invalid address") from None
    if not host or not port:
        raise ValueError("invalid address")
    return parts, host, port


def detect_source_type(source_url: str) -> str:
    try:
        parts, host, _ = split_source_url(source_url)
    except ValueError:
        return SOURCE_TYPE_UNKNOWN
    return SOURCE_TYPE_UNKNOWN if _is_blocked_host(host) else _source_type(parts)


def redact_source_url(source_url: str) -> str:
    """The address without anything that can contain a password."""
    try:
        parts, _, _ = split_source_url(source_url)
    except ValueError:
        return ""
    if _has_misplaced_login(parts):
        return f"{parts.scheme}://***"

    host_and_port = parts.netloc.rpartition("@")[2]
    # Some cameras expect the login in the path: /user=admin&password=...
    path = _SECRET_IN_PATH.sub(r"\1***", parts.path)
    return f"{parts.scheme}://{host_and_port}{path}"


def resolve_camera_host(host: str, port: int) -> list[str]:
    """The IP addresses of a camera. Raises BlockedAddressError or OSError."""
    try:
        results = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except UnicodeError:
        raise OSError("invalid host name") from None

    addresses = list(dict.fromkeys(str(result[4][0]) for result in results))
    # Local names (.local) often have a link-local IPv6 address besides the normal one.
    # It cannot be used without naming the network interface, so it is just left out.
    usable = [address for address in addresses if not address.lower().startswith("fe80:")]
    if not usable or any(is_blocked_ip(address) for address in usable):
        raise BlockedAddressError()
    return usable


def connect_to_camera(host: str, port: int, timeout: float) -> socket.socket:
    """Connects to exactly the addresses that were checked.

    If the name was resolved again for the connection, it could lead somewhere else by then.
    """
    error: OSError | None = None
    for address in resolve_camera_host(host, port):
        try:
            return socket.create_connection((address, port), timeout=timeout)
        except OSError as exc:
            error = exc
    raise error or OSError("no address found")
