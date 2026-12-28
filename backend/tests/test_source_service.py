import socket

import pytest

from app.services import source_service
from app.services.source_service import (
    BlockedAddressError,
    connect_to_camera,
    detect_source_type,
    redact_source_url,
    resolve_camera_host,
    validate_host,
    validate_source_url,
)


@pytest.mark.parametrize(
    "address",
    [
        "rtsp://192.168.1.20/stream",
        "rtsp://user:p%40ss%23word@192.168.1.20:554/Streaming/Channels/101?transportmode=unicast",
        "rtsp://10.0.0.5:554/user=admin&password=x&channel=1&stream=0.sdp",
        "rtsp://172.16.0.9",
        "rtsp://100.64.0.9/cam",  # Tailscale and similar networks
        "rtsps://camera.local:322/live",
        "rtsp://demo-camera:8554/stream",
        "rtsp://my_camera:8554/stream",
        "rtsp://camera.invalid:554/x",
        "rtsp://[fd00::20]:554/stream",
        "http://192.168.1.20/live/index.m3u8",
        "https://example.com/live/INDEX.M3U8?token=abc",
        "rtsp://192.168.1.20:65535/x",
    ],
)
def test_real_camera_addresses_are_accepted(address):
    assert validate_source_url(address) == address


def test_length_limit():
    longest = "rtsp://192.168.1.20/".ljust(source_service.MAX_ADDRESS_LENGTH, "a")

    assert validate_source_url(longest) == longest
    with pytest.raises(ValueError, match="longer than 2048"):
        validate_source_url(longest + "a")


def test_spaces_around_are_removed_and_the_scheme_is_lower_case():
    assert validate_source_url("  RTSP://192.168.1.20/Stream\n") == "rtsp://192.168.1.20/Stream"


@pytest.mark.parametrize(
    "address",
    [
        "",
        "   ",
        "192.168.1.20",
        "//192.168.1.20/stream",
        "file:///etc/passwd",
        "ftp://192.168.1.20/index.m3u8",
        "concat:/etc/passwd|/etc/hosts",
        "-i /etc/passwd",
        "-f",
        "javascript:alert(1)//index.m3u8",
        "http://192.168.1.20/",
        "http://192.168.1.20/video.mp4",
        "http://192.168.1.20/admin?x=.m3u8",
        "rtsp://",
        "rtsp:///stream",
        "rtsp://user:password@/stream",
        "rtsp://192.168.1.20:0/x",
        "rtsp://192.168.1.20:65536/x",
        "rtsp://192.168.1.20:-1/x",
        "rtsp://192.168.1.20:abc/x",
        "rtsp://192.168.1.20:/x",
        "rtsp://[fd00::20/x",
        "rtsp://fd00::20/x",
        "rtsp://-camera/x",
        "rtsp://camera-/x",
        "rtsp://cam..local/x",
        "rtsp://" + "a" * 64 + "/x",
        "rtsp://" + "a." * 127 + "com/x",
        "rtsp://cam era/x",
        "rtsp://camera/x y",
        "rtsp://camera/x\r\nHost: evil",
        "rtsp://camera/x\x00",
        "rtsp://camera/%0d%0aX",
        "rtsp://camera/%",
        "rtsp://camera/%zz",
        "rtsp://user:100%@camera/x",
        "rtsp://user:pa#ss@camera/x",
        "rtsp://user:pa/ss@camera/x",
        "rtsp://user:12/34@camera/x",
        "rtsp://user:pa?ss@camera/x",
        "rtsp://evil.example\\@192.168.1.20/x",
        "rtsp://\u2460\u2461\u2466.0.0.1/x",  # circled digits that turn into 127
        "rtsp://k\u00e4mera/x",
    ],
)
def test_other_addresses_are_refused(address):
    with pytest.raises(ValueError):
        validate_source_url(address)


BLOCKED_HOSTS = [
    "localhost",
    "LOCALHOST",
    "localhost.",
    "camera.localhost",
    "127.0.0.1",
    "127.255.255.254",
    "0.0.0.0",
    "0.1.2.3",
    "169.254.169.254",
    "169.254.0.1",
    "224.0.0.1",
    "239.255.255.250",
    "255.255.255.255",
    "240.0.0.1",
    "100.100.100.200",
    "168.63.129.16",
    "::",
    "::1",
    "fe80::1",
    "ff02::1",
    "::ffff:127.0.0.1",
    "::ffff:169.254.169.254",
    "::127.0.0.1",
    "64:ff9b::7f00:1",
    "2002:7f00:1::",
    "fd00:ec2::254",
]


@pytest.mark.parametrize("host", BLOCKED_HOSTS)
def test_blocked_hosts(host):
    with pytest.raises(BlockedAddressError):
        validate_host(host)
    in_url = f"[{host}]" if ":" in host else host
    with pytest.raises(BlockedAddressError):
        validate_source_url(f"rtsp://user:pw@{in_url}:554/x")
    # Addresses that were stored before the check existed are not used either.
    assert detect_source_type(f"rtsp://{in_url}/x") == "unknown"


@pytest.mark.parametrize(
    "host",
    [
        "127.1",
        "2130706433",
        "0x7f000001",
        "0x7f.1",
        "017700000001",
        "127.0.0.01",
        "0177.0.0.1",
        "1.2.3.4.5",
        "256.1.1.1",
    ],
)
def test_unusual_ways_to_write_an_ip_address_are_refused(host):
    with pytest.raises(ValueError):
        validate_host(host)


@pytest.mark.parametrize(
    "host",
    [
        "192.168.1.20",
        "10.0.0.1",
        "8.8.8.8",
        "fd00::20",
        "64:ff9b::c0a8:114",
        "camera",
        "camera.example.",
        "3com.example",
    ],
)
def test_usual_hosts_are_accepted(host):
    assert validate_host(host) == host


@pytest.mark.parametrize(
    "host",
    ["", ".", "a b", "a/b", "user@camera", "192.168.1.5:80", "http://192.168.1.5", "*", "caf\u00e9"],
)
def test_broken_hosts_are_refused(host):
    with pytest.raises(ValueError):
        validate_host(host)


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("rtsp://10.0.0.5/live", "rtsp"),
        ("rtsps://10.0.0.5/live", "rtsp"),
        ("http://10.0.0.5/live.m3u8", "hls"),
        ("https://10.0.0.5/live.M3U8?x=1", "hls"),
        ("http://10.0.0.5/live.mp4", "unknown"),
        ("ftp://10.0.0.5/live.m3u8", "unknown"),
        ("rtsp://10.0.0.5:99999/live", "unknown"),
        ("rtsp://[broken/live", "unknown"),
        ("", "unknown"),
    ],
)
def test_source_type(address, expected):
    assert detect_source_type(address) == expected


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("rtsp://admin:SECRET@10.0.0.5:554/live?key=SECRET", "rtsp://10.0.0.5:554/live"),
        ("rtsp://SECRET@10.0.0.5/live", "rtsp://10.0.0.5/live"),
        ("rtsp://a:SE@CRET@10.0.0.5/live", "rtsp://10.0.0.5/live"),
        ("rtsp://10.0.0.5/user=admin&password=SECRET&channel=1", "rtsp://10.0.0.5/user=admin&password=***"),
        ("rtsp://10.0.0.5/user=admin_password=SECRET_channel=1", "rtsp://10.0.0.5/user=admin_password=***"),
        # Stored before addresses were checked
        ("rtsp://admin:12/SECRET@10.0.0.5/live", "rtsp://***"),
        ("rtsp://admin:SECRET/x@10.0.0.5/live", ""),
        ("rtsp://admin:SECRET#x@10.0.0.5/live", ""),
        ("http://admin:SECRET@[broken/x.m3u8", ""),
        ("", ""),
    ],
)
def test_redacted_address_contains_no_password(address, expected):
    assert redact_source_url(address) == expected
    assert "SECRET" not in redact_source_url(address)


def test_error_messages_do_not_repeat_the_address():
    for address in ["rtsp://a:SECRET/x@cam/x", "rtsp://a:SECRET@localhost/x", "rtsp://a:SEC RET@cam/x"]:
        with pytest.raises(ValueError) as error:
            validate_source_url(address)
        assert "SEC" not in str(error.value)


@pytest.fixture
def dns(monkeypatch):
    """Answers for host names, without a real DNS server."""

    def answer(*addresses):
        def fake_getaddrinfo(host, port, *args, **kwargs):
            return [
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))
                for address in addresses
            ]

        monkeypatch.setattr(source_service.socket, "getaddrinfo", fake_getaddrinfo)

    return answer


def test_name_that_leads_to_a_blocked_address_is_refused(dns):
    for addresses in (
        ["127.0.0.1"],
        ["169.254.169.254"],
        ["192.168.1.20", "127.0.0.1"],
        ["::1"],
        ["fe80::1"],
    ):
        dns(*addresses)
        with pytest.raises(BlockedAddressError):
            resolve_camera_host("camera.example", 554)


def test_link_local_ipv6_address_next_to_a_normal_one_is_left_out(dns):
    dns("fe80::1", "192.168.1.20")

    assert resolve_camera_host("camera.local", 554) == ["192.168.1.20"]


def test_name_is_resolved_only_once(monkeypatch):
    answers = iter(["192.168.1.20", "127.0.0.1"])
    connected = []

    def changing_dns(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (next(answers), port))]

    monkeypatch.setattr(source_service.socket, "getaddrinfo", changing_dns)
    monkeypatch.setattr(
        source_service.socket, "create_connection", lambda address, timeout: connected.append(address)
    )

    connect_to_camera("camera.example", 554, timeout=1)

    assert connected == [("192.168.1.20", 554)]


def test_all_addresses_of_a_name_are_tried(dns, monkeypatch):
    dns("192.168.1.20", "192.168.1.21")
    tried = []

    def refuse(address, timeout):
        tried.append(address[0])
        raise ConnectionRefusedError("refused")

    monkeypatch.setattr(source_service.socket, "create_connection", refuse)

    with pytest.raises(ConnectionRefusedError):
        connect_to_camera("camera.example", 554, timeout=1)
    assert tried == ["192.168.1.20", "192.168.1.21"]


def test_invalid_name_in_the_database_is_an_ordinary_connection_error():
    with pytest.raises(OSError):
        resolve_camera_host("a..b", 554)
