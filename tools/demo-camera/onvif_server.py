"""The ONVIF service of the virtual camera: enough of it to look around.

It checks the login the way real cameras do: a password digest, a time that is close to the
clock of the camera, and a random number that must not be used twice.
"""

import base64
import hashlib
import hmac
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from xml.etree import ElementTree
from xml.sax.saxutils import escape

PORT = 8000
USERNAME, PASSWORD = "camera", "demo"
PROFILE = "main"

MAX_REQUEST_BYTES = 64_000
LOGIN_WINDOW = timedelta(seconds=60)

# At full speed, the view crosses the whole range in two seconds.
FULL_SPEED = 1.0
# A real camera also stops on its own when nobody sends a stop.
DEFAULT_TIMEOUT_SECONDS = 5

# Names from the standards, not addresses that anything connects to.
NS = {
    "s": "http://www.w3.org/2003/05/soap-envelope",  # NOSONAR
    "ter": "http://www.onvif.org/ver10/error",  # NOSONAR
    "tt": "http://www.onvif.org/ver10/schema",  # NOSONAR
    "tds": "http://www.onvif.org/ver10/device/wsdl",  # NOSONAR
    "trt": "http://www.onvif.org/ver10/media/wsdl",  # NOSONAR
    "tptz": "http://www.onvif.org/ver20/ptz/wsdl",  # NOSONAR
    "wsse": "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd",  # NOSONAR
    "wsu": "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd",  # NOSONAR
}
DIGEST_TYPE = (
    "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0"  # NOSONAR
    "#PasswordDigest"
)
SPACES = "http://www.onvif.org/ver10/tptz"  # NOSONAR

SERVICES = {
    "tds": "/onvif/device_service",
    "trt": "/onvif/media_service",
    "tptz": "/onvif/ptz_service",
}
WITHOUT_LOGIN = {"GetSystemDateAndTime", "GetServices", "GetCapabilities"}


class Fault(Exception):
    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason


class Motor:
    """Moves the view with a speed until somebody stops it or the time is up."""

    def __init__(self, view) -> None:
        self._view = view
        self._lock = threading.Lock()
        self._speed = [0.0, 0.0, 0.0]
        self._last = time.monotonic()
        self._ends_at = 0.0

    def advance(self) -> None:
        """Bring the view up to date. The camera calls this for every frame."""
        with self._lock:
            self._advance()

    def _advance(self) -> None:
        now = time.monotonic()
        elapsed = max(0.0, min(now, self._ends_at) - self._last)
        self._view.move(*(speed * FULL_SPEED * elapsed for speed in self._speed))
        self._last = now
        if now >= self._ends_at:
            self._speed = [0.0, 0.0, 0.0]

    def start(self, pan_tilt: tuple[float, float] | None, zoom: float | None, seconds: float) -> None:
        with self._lock:
            self._advance()
            if pan_tilt is not None:
                self._speed[0:2] = pan_tilt
            if zoom is not None:
                self._speed[2] = zoom
            self._ends_at = self._last + seconds

    def stop(self, pan_tilt: bool, zoom: bool) -> None:
        with self._lock:
            self._advance()
            if pan_tilt:
                self._speed[0:2] = 0.0, 0.0
            if zoom:
                self._speed[2] = 0.0

    def status(self) -> tuple[float, float, float, bool, bool]:
        """Pan, tilt, zoom, and whether pan/tilt and zoom are moving."""
        with self._lock:
            self._advance()
            moving = bool(self._speed[0] or self._speed[1]), bool(self._speed[2])
            return self._view.pan, self._view.tilt, self._view.zoom, *moving


class Login:
    """Checks the WS-Security header of a request."""

    def __init__(self, now) -> None:
        self._now = now
        self._lock = threading.Lock()
        self._used: dict[bytes, datetime] = {}

    def check(self, envelope: ElementTree.Element) -> None:
        token = envelope.find("s:Header/wsse:Security/wsse:UsernameToken", NS)
        if token is None or not self._is_valid(token):
            raise Fault("ter:NotAuthorized", "Sender not authorized")

    def _is_valid(self, token: ElementTree.Element) -> bool:
        password = token.find("wsse:Password", NS)
        if password is None or password.get("Type") != DIGEST_TYPE:
            return False
        created_text = token.findtext("wsu:Created", "", NS)
        try:
            nonce = base64.b64decode(token.findtext("wsse:Nonce", "", NS), validate=True)
            digest = base64.b64decode(password.text or "", validate=True)
            created = datetime.fromisoformat(created_text)
            age = abs(self._now() - created)
        except (ValueError, TypeError):
            # TypeError: a time without a zone.
            return False

        # WS-Security prescribes SHA-1 here.
        expected = hashlib.sha1(nonce + created_text.encode() + PASSWORD.encode()).digest()  # NOSONAR  # nosec B324
        if (
            not nonce
            or token.findtext("wsse:Username", "", NS) != USERNAME
            or not hmac.compare_digest(digest, expected)
            or age > LOGIN_WINDOW
        ):
            return False

        with self._lock:
            # An older nonce cannot come back: its time is outside the window by then.
            oldest = self._now() - LOGIN_WINDOW
            self._used = {key: when for key, when in self._used.items() if when >= oldest}
            if nonce in self._used:
                return False
            self._used[nonce] = created
        return True


class _NoDoctype(ElementTree.TreeBuilder):
    def doctype(self, name, public_id, system_id) -> None:
        raise ValueError("DOCTYPE is not allowed")


def _seconds(duration: str | None) -> float:
    """The length of an XML duration such as PT1.5S. Days and longer make no sense here."""
    if duration is None:
        return DEFAULT_TIMEOUT_SECONDS
    match = re.fullmatch(r"PT(?=\d)(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?", duration.strip())
    if not match:
        raise Fault("ter:InvalidArgVal", "Timeout is not valid")
    hours, minutes, seconds = (float(part or 0) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds


def _speeds(element: ElementTree.Element, *names: str) -> tuple[float, ...]:
    try:
        speeds = tuple(float(element.get(name, "")) for name in names)
    except ValueError:
        speeds = ()
    if not speeds or not all(-1 <= speed <= 1 for speed in speeds):
        raise Fault("ter:InvalidArgVal", "Velocity is not valid")
    return speeds


def _flag(element: ElementTree.Element, name: str) -> bool | None:
    text = element.findtext(name, None, NS)
    return None if text is None else text.strip() in ("true", "1")


class OnvifService:
    def __init__(self, view, clock_offset: timedelta = timedelta(0)) -> None:
        self.motor = Motor(view)
        self._now = lambda: datetime.now(timezone.utc) + clock_offset
        self._login = Login(self._now)

    def answer(self, path: str, base_url: str, content: bytes) -> str:
        """Carry out one request. Returns the content of the SOAP body."""
        try:
            envelope = ElementTree.fromstring(content, ElementTree.XMLParser(target=_NoDoctype()))  # nosec B314
        except (ElementTree.ParseError, ValueError, LookupError):
            raise Fault("ter:WellFormed", "The request is not valid XML") from None
        body = envelope.find("s:Body", NS)
        if body is None or len(body) != 1:
            raise Fault("ter:WellFormed", "The request has no SOAP body")

        request = body[0]
        namespace, _, name = request.tag.lstrip("{").rpartition("}")
        prefix = next((key for key in SERVICES if NS[key] == namespace), None)
        operation = getattr(self, f"_{prefix}_{name}", None)
        if operation is None or SERVICES[prefix] != path:
            raise Fault("ter:ActionNotSupported", "This camera does not know the request")
        if name not in WITHOUT_LOGIN:
            self._login.check(envelope)
        return f"<{prefix}:{name}Response>{operation(request, base_url)}</{prefix}:{name}Response>"

    def _tds_GetSystemDateAndTime(self, request, base_url) -> str:
        now = self._now()
        return (
            "<tds:SystemDateAndTime><tt:DateTimeType>NTP</tt:DateTimeType>"
            "<tt:DaylightSavings>false</tt:DaylightSavings>"
            "<tt:TimeZone><tt:TZ>UTC0</tt:TZ></tt:TimeZone><tt:UTCDateTime>"
            f"<tt:Time><tt:Hour>{now.hour}</tt:Hour><tt:Minute>{now.minute}</tt:Minute>"
            f"<tt:Second>{now.second}</tt:Second></tt:Time>"
            f"<tt:Date><tt:Year>{now.year}</tt:Year><tt:Month>{now.month}</tt:Month>"
            f"<tt:Day>{now.day}</tt:Day></tt:Date></tt:UTCDateTime></tds:SystemDateAndTime>"
        )

    def _tds_GetServices(self, request, base_url) -> str:
        return "".join(
            f"<tds:Service><tds:Namespace>{NS[prefix]}</tds:Namespace>"
            f"<tds:XAddr>{base_url}{path}</tds:XAddr>"
            "<tds:Version><tt:Major>2</tt:Major><tt:Minor>0</tt:Minor></tds:Version></tds:Service>"
            for prefix, path in SERVICES.items()
        )

    def _tds_GetCapabilities(self, request, base_url) -> str:
        return (
            "<tds:Capabilities>"
            f"<tt:Device><tt:XAddr>{base_url}{SERVICES['tds']}</tt:XAddr></tt:Device>"
            f"<tt:Media><tt:XAddr>{base_url}{SERVICES['trt']}</tt:XAddr>"
            "<tt:StreamingCapabilities/></tt:Media>"
            f"<tt:PTZ><tt:XAddr>{base_url}{SERVICES['tptz']}</tt:XAddr></tt:PTZ>"
            "</tds:Capabilities>"
        )

    def _trt_GetProfiles(self, request, base_url) -> str:
        return (
            f'<trt:Profiles token="{PROFILE}" fixed="true"><tt:Name>Main stream</tt:Name>'
            '<tt:PTZConfiguration token="ptz"><tt:Name>PTZ</tt:Name><tt:UseCount>1</tt:UseCount>'
            "<tt:NodeToken>ptz-node</tt:NodeToken>"
            "<tt:DefaultContinuousPanTiltVelocitySpace>"
            f"{SPACES}/PanTiltSpaces/VelocityGenericSpace"
            "</tt:DefaultContinuousPanTiltVelocitySpace>"
            "<tt:DefaultContinuousZoomVelocitySpace>"
            f"{SPACES}/ZoomSpaces/VelocityGenericSpace"
            "</tt:DefaultContinuousZoomVelocitySpace>"
            f"<tt:DefaultPTZTimeout>PT{DEFAULT_TIMEOUT_SECONDS}S</tt:DefaultPTZTimeout>"
            "</tt:PTZConfiguration></trt:Profiles>"
        )

    def _tptz_ContinuousMove(self, request, base_url) -> str:
        self._check_profile(request)
        pan_tilt = request.find("tptz:Velocity/tt:PanTilt", NS)
        zoom = request.find("tptz:Velocity/tt:Zoom", NS)
        if pan_tilt is None and zoom is None:
            raise Fault("ter:InvalidArgVal", "Velocity is not valid")
        self.motor.start(
            None if pan_tilt is None else _speeds(pan_tilt, "x", "y"),
            None if zoom is None else _speeds(zoom, "x")[0],
            _seconds(request.findtext("tptz:Timeout", None, NS)),
        )
        return ""

    def _tptz_Stop(self, request, base_url) -> str:
        self._check_profile(request)
        pan_tilt, zoom = _flag(request, "tptz:PanTilt"), _flag(request, "tptz:Zoom")
        if pan_tilt is None and zoom is None:
            pan_tilt = zoom = True
        self.motor.stop(bool(pan_tilt), bool(zoom))
        return ""

    def _tptz_GetStatus(self, request, base_url) -> str:
        self._check_profile(request)
        pan, tilt, zoom, turning, zooming = self.motor.status()
        return (
            "<tptz:PTZStatus><tt:Position>"
            f'<tt:PanTilt x="{pan:.3f}" y="{tilt:.3f}"/><tt:Zoom x="{zoom:.3f}"/></tt:Position>'
            f"<tt:MoveStatus><tt:PanTilt>{'MOVING' if turning else 'IDLE'}</tt:PanTilt>"
            f"<tt:Zoom>{'MOVING' if zooming else 'IDLE'}</tt:Zoom></tt:MoveStatus>"
            f"<tt:UtcTime>{self._now():%Y-%m-%dT%H:%M:%SZ}</tt:UtcTime></tptz:PTZStatus>"
        )

    def _check_profile(self, request) -> None:
        if request.findtext("tptz:ProfileToken", "", NS) != PROFILE:
            raise Fault("ter:InvalidArgVal", "There is no such profile")


def _envelope(content: str) -> bytes:
    namespaces = " ".join(
        f'xmlns:{prefix}="{uri}"' for prefix, uri in NS.items() if not prefix.startswith("ws")
    )
    return (
        f'<?xml version="1.0" encoding="utf-8"?><s:Envelope {namespaces}>'
        f"<s:Body>{content}</s:Body></s:Envelope>"
    ).encode()


def start_onvif_server(service: OnvifService) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        timeout = 5

        def do_POST(self) -> None:
            length = self.headers.get("Content-Length", "")
            if not length.isdecimal() or int(length) > MAX_REQUEST_BYTES:
                self.send_error(413)
                return
            # Cameras answer ONVIF over plain HTTP, and so does this one.
            base_url = f"http://{escape(self.headers.get('Host', ''))}"  # NOSONAR
            status = 200
            try:
                answer = service.answer(self.path, base_url, self.rfile.read(int(length)))
            except Fault as fault:
                status = 400
                answer = (
                    "<s:Fault><s:Code><s:Value>s:Sender</s:Value><s:Subcode>"
                    f"<s:Value>{fault.code}</s:Value></s:Subcode></s:Code>"
                    f'<s:Reason><s:Text xml:lang="en">{fault.reason}</s:Text></s:Reason></s:Fault>'
                )
                print(f"ONVIF request refused: {fault.reason}")
            content = _envelope(answer)
            self.send_response(status)
            self.send_header("Content-Type", "application/soap+xml; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, *args) -> None:
            pass  # One line per request would hide the messages that matter.

    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)  # nosec B104
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
