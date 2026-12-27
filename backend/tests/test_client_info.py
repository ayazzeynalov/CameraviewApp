import pytest
from starlette.requests import Request

from app.core import client_info
from app.core.config import get_settings


def request_with(headers=(), peer="172.18.0.5", scheme="http"):
    return Request(
        {
            "type": "http",
            "method": "POST",
            "scheme": scheme,
            "path": "/",
            "query_string": b"",
            "client": (peer, 1234),
            "server": ("backend", 8000),
            "headers": [(name.lower().encode(), value.encode()) for name, value in headers],
        }
    )


@pytest.fixture
def proxies(monkeypatch):
    def set_count(count):
        monkeypatch.setattr(get_settings(), "trusted_proxy_count", count)

    return set_count


@pytest.mark.parametrize(
    ("count", "forwarded", "expected"),
    [
        (0, ["203.0.113.7"], "172.18.0.5"),  # nobody to trust: the header is a claim
        (1, [], "172.18.0.5"),
        (1, ["203.0.113.7"], "203.0.113.7"),
        (1, ["1.1.1.1, 203.0.113.7"], "203.0.113.7"),  # 1.1.1.1 was sent by the client
        (1, ["1.1.1.1", "203.0.113.7"], "203.0.113.7"),  # the same in two headers
        (2, ["1.1.1.1, 203.0.113.7, 10.0.0.2"], "203.0.113.7"),
        (5, ["203.0.113.7"], "203.0.113.7"),
        (1, ["203.0.113.7:4711"], "203.0.113.7"),
        (1, ["[2001:db8::1]:4711"], "2001:db8::1"),
        (1, ["::ffff:203.0.113.7"], "203.0.113.7"),
        (1, ["fe80::1%" + "x" * 500], "fe80::1"),
        (1, ["not-an-address"], "172.18.0.5"),
        (1, ["1.1.1.1, "], "172.18.0.5"),
    ],
)
def test_client_address(proxies, count, forwarded, expected):
    proxies(count)
    request = request_with([("X-Forwarded-For", value) for value in forwarded])

    assert client_info.client_address(request) == expected


def test_ipv6_addresses_of_one_customer_count_as_one():
    first = client_info.address_group("2001:db8:1:2::1")

    assert first == client_info.address_group("2001:db8:1:2:ffff::9")
    assert first != client_info.address_group("2001:db8:1:3::1")
    assert client_info.address_group("203.0.113.7") == "203.0.113.7"
    assert client_info.address_group("unknown") == "unknown"


@pytest.mark.parametrize(
    ("headers", "expected"),
    [
        ([], None),
        ([("Origin", "http://cam.local")], True),
        ([("Origin", "http://CAM.local:80")], True),
        ([("Origin", "http://evil.example")], False),
        ([("Origin", "http://cam.local.evil.example")], False),
        ([("Origin", "null")], False),
        ([("Origin", "http://[broken")], False),
        ([("Origin", "http://cam.local:99999999")], False),
        ([("Sec-Fetch-Site", "same-origin")], True),
        ([("Sec-Fetch-Site", "same-site"), ("Origin", "http://cam.local")], False),
        ([("Sec-Fetch-Site", "cross-site")], False),
        ([("Sec-Fetch-Site", "none")], False),
        # Listed in CORS_ORIGINS, so it is one of our own pages.
        ([("Sec-Fetch-Site", "same-site"), ("Origin", "http://localhost:3000")], True),
    ],
)
def test_same_origin(headers, expected):
    request = request_with([("Host", "cam.local"), *headers])

    assert client_info.is_same_origin(request) is expected


def test_same_origin_compares_ports_when_the_proxy_passes_them_on():
    def check(host, origin):
        return client_info.is_same_origin(request_with([("Host", host), ("Origin", origin)]))

    assert check("cam.local:8080", "http://cam.local:8080") is True
    assert check("cam.local:8080", "http://cam.local:9000") is False
    assert check("cam.local:8080", "http://cam.local") is False
    assert check("[fd00::1]:8080", "http://[fd00::1]:8080") is True
    # Nginx leaves the port out with "$host".
    assert check("cam.local", "http://cam.local:8080") is True


def test_wildcard_in_cors_origins_does_not_switch_the_check_off(monkeypatch):
    monkeypatch.setattr(get_settings(), "cors_origins", ["*"])
    request = request_with([("Host", "cam.local"), ("Origin", "http://evil.example")])

    assert client_info.is_same_origin(request) is False


@pytest.mark.parametrize(
    ("scheme", "forwarded", "expected"),
    [
        ("http", None, False),
        ("https", None, True),
        ("http", "https", True),
        ("http", "http", False),
        ("http", "https, http", False),
    ],
)
def test_https_detection(scheme, forwarded, expected):
    headers = [("X-Forwarded-Proto", forwarded)] if forwarded else []

    assert client_info.is_https(request_with(headers, scheme=scheme)) is expected
