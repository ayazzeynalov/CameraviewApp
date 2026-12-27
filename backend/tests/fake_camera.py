"""A camera for tests: answers ONVIF calls on this computer and remembers them."""

import base64
import hashlib
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from xml.etree import ElementTree

USERNAME = "viewer"
PASSWORD = "camera-secret-4711"

ENVELOPE = (
    '<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"'
    ' xmlns:tt="http://www.onvif.org/ver10/schema"'
    ' xmlns:tds="http://www.onvif.org/ver10/device/wsdl"'
    ' xmlns:trt="http://www.onvif.org/ver10/media/wsdl"><s:Body>{}</s:Body></s:Envelope>'
)
# The first profile cannot be moved, so taking just any profile is not enough.
PROFILES = (
    '<trt:GetProfilesResponse><trt:Profiles token="fixed"><tt:Name>Fixed</tt:Name></trt:Profiles>'
    '<trt:Profiles token="ptz &amp; main"><tt:Name>Main</tt:Name>'
    '<tt:PTZConfiguration token="c"/></trt:Profiles></trt:GetProfilesResponse>'
)


def fault(code: str, text: str) -> tuple[int, str]:
    return 400, (
        f"<s:Fault><s:Code><s:Value>s:Sender</s:Value><s:Subcode><s:Value>{code}</s:Value>"
        f'</s:Subcode></s:Code><s:Reason><s:Text xml:lang="en">{text}</s:Text></s:Reason></s:Fault>'
    )


class FakeCamera:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []  # (path, name of the call)
        self.requests: list[ElementTree.Element] = []
        self.clock_offset = timedelta(0)
        self.has_ptz = True
        # Name of a call: (HTTP status, content of the SOAP body, or bytes to send as they are)
        self.answers: dict[str, tuple[int, str | bytes]] = {}

        camera = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                content = self.rfile.read(int(self.headers["Content-Length"]))
                status, answer = camera._answer(self.path, content)
                if isinstance(answer, str):
                    answer = ENVELOPE.format(answer).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)

            def log_message(self, *args) -> None:
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._server.server_port
        # The short interval is for close(), which otherwise waits half a second.
        threading.Thread(target=self._server.serve_forever, args=(0.01,), daemon=True).start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def names(self) -> list[str]:
        return [name for _, name in self.calls]

    def request(self, name: str) -> ElementTree.Element:
        """What the client sent in its last call with this name."""
        return self.requests[len(self.calls) - 1 - self.names()[::-1].index(name)]

    def _answer(self, path: str, content: bytes) -> tuple[int, str | bytes]:
        envelope = ElementTree.fromstring(content)
        request = envelope.find("{*}Body")[0]
        name = request.tag.rpartition("}")[2]
        self.calls.append((path, name))
        self.requests.append(request)

        now = datetime.now(timezone.utc) + self.clock_offset
        if name in self.answers:
            return self.answers[name]
        if name == "GetSystemDateAndTime":
            return 200, (
                "<tds:GetSystemDateAndTimeResponse><tds:SystemDateAndTime><tt:UTCDateTime>"
                f"<tt:Time><tt:Hour>{now.hour}</tt:Hour><tt:Minute>{now.minute}</tt:Minute>"
                f"<tt:Second>{now.second}</tt:Second></tt:Time>"
                f"<tt:Date><tt:Year>{now.year}</tt:Year><tt:Month>{now.month}</tt:Month>"
                f"<tt:Day>{now.day}</tt:Day></tt:Date></tt:UTCDateTime>"
                "</tds:SystemDateAndTime></tds:GetSystemDateAndTimeResponse>"
            )
        if not self._login_is_right(envelope, now):
            return fault("ter:NotAuthorized", "Sender not authorized")
        if name == "GetServices":
            # The address is wrong on purpose, as it is behind a port forwarding.
            services = {"ver10/media": "media"} | ({"ver20/ptz": "ptz"} if self.has_ptz else {})
            return 200, "<tds:GetServicesResponse>{}</tds:GetServicesResponse>".format(
                "".join(
                    f"<tds:Service><tds:Namespace>http://www.onvif.org/{key}/wsdl</tds:Namespace>"
                    f"<tds:XAddr>http://192.0.2.1/onvif/{value}</tds:XAddr></tds:Service>"
                    for key, value in services.items()
                )
            )
        if name == "GetProfiles":
            return 200, PROFILES
        return 200, ""

    def _login_is_right(self, envelope: ElementTree.Element, now: datetime) -> bool:
        token = envelope.find("{*}Header/{*}Security/{*}UsernameToken")
        if token is None or token.findtext("{*}Username") != USERNAME:
            return False
        created = token.findtext("{*}Created")
        nonce = base64.b64decode(token.findtext("{*}Nonce"))
        expected = hashlib.sha1(nonce + created.encode() + PASSWORD.encode()).digest()
        return (
            base64.b64decode(token.findtext("{*}Password")) == expected
            and abs(now - datetime.fromisoformat(created)) < timedelta(seconds=30)
        )
