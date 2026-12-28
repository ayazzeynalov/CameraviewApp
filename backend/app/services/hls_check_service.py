"""Asks an HLS address whether it answers, without being led to blocked addresses."""

import base64
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlunsplit
from urllib.request import (
    HTTPDefaultErrorHandler,
    HTTPErrorProcessor,
    HTTPHandler,
    HTTPRedirectHandler,
    HTTPSHandler,
    OpenerDirector,
    Request,
    UnknownHandler,
)

from app.services.source_service import BlockedAddressError, connect_to_camera, split_source_url


class _CheckedConnection:
    """Every connection goes through the address check, also after a redirect."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # http.client calls this to open the socket and adds TLS afterwards.
        self._create_connection = lambda address, timeout, _source: connect_to_camera(
            *address, timeout
        )


class _HTTPConnection(_CheckedConnection, HTTPConnection):
    pass


class _HTTPSConnection(_CheckedConnection, HTTPSConnection):
    pass


class _HTTPHandler(HTTPHandler):
    def http_open(self, req):
        return self.do_open(_HTTPConnection, req)


class _HTTPSHandler(HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_HTTPSConnection, req, context=self._context)


class _RedirectHandler(HTTPRedirectHandler):
    """Keeps the login for a redirect on the same server and drops it for any other."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new_request = super().redirect_request(req, fp, code, msg, headers, newurl)
        login = req.unredirected_hdrs.get("Authorization")
        if new_request and login and (new_request.type, new_request.host) == (req.type, req.host):
            new_request.add_unredirected_header("Authorization", login)
        return new_request


def _build_opener() -> OpenerDirector:
    # urlopen() would also follow a redirect to ftp:// and use proxies from the environment.
    opener = OpenerDirector()
    for handler in (
        _HTTPHandler,
        _HTTPSHandler,
        _RedirectHandler,
        HTTPDefaultErrorHandler,
        HTTPErrorProcessor,
        UnknownHandler,
    ):
        opener.add_handler(handler())
    return opener


def _build_request(hls_url: str, method: str) -> Request:
    parts, _, _ = split_source_url(hls_url)
    # urllib takes "user:password@host" for a host name, so the login goes into a header.
    login, _, host_and_port = parts.netloc.rpartition("@")
    request = Request(
        urlunsplit((parts.scheme, host_and_port, parts.path, parts.query, "")), method=method
    )
    if login:
        username, _, password = login.partition(":")
        credentials = f"{unquote(username)}:{unquote(password)}".encode()
        # "Unredirected" means that urllib does not copy it to the next server by itself.
        request.add_unredirected_header(
            "Authorization", f"Basic {base64.b64encode(credentials).decode()}"
        )
    if method == "GET":
        request.add_header("Range", "bytes=0-1024")
    return request


def is_hls_reachable(hls_url: str, timeout_seconds: float = 4.0) -> tuple[bool, str]:
    """Raises BlockedAddressError if the address or a redirect leads to a blocked one."""
    opener = _build_opener()
    problem = "no answer"

    # Some HLS servers reject HEAD requests.
    for method in ("HEAD", "GET"):
        try:
            with opener.open(_build_request(hls_url, method), timeout=timeout_seconds) as response:
                return True, f"HLS endpoint reachable (HTTP {response.status})"
        except BlockedAddressError:
            raise
        except HTTPError as exc:
            problem = f"HTTP {exc.code}"
        except URLError as exc:
            problem = str(exc.reason)
        except OSError as exc:
            problem = str(exc)
        except (HTTPException, ValueError):
            # These messages can repeat parts of the address, and with it the password.
            problem = "invalid answer or address"

    return False, f"HLS endpoint unreachable ({problem})"
