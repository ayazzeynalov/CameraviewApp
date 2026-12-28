"""A small ONVIF client: only the calls that are needed to move a camera.

ONVIF is SOAP over HTTP. The login follows WS-Security: every request carries a hash of
the password, a random number and the time, so the password itself is never sent.

The texts of the exceptions are for the log. They name the call and the kind of problem,
but never the password or what the camera wrote. ptz_service has the texts for users.
"""

import base64
import hashlib
import http.client
import os
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from xml.etree import ElementTree
from xml.sax.saxutils import escape

from app.services.source_service import resolve_camera_host

DEFAULT_PORT = 80
TIMEOUT_SECONDS = 3
MAX_ANSWER_BYTES = 1_000_000

# Every ONVIF camera answers here. The camera itself tells where its other services are.
DEVICE_PATH = "/onvif/device_service"

# These are names from the standards, not addresses that anything connects to.
DEVICE = "http://www.onvif.org/ver10/device/wsdl"  # NOSONAR
MEDIA = "http://www.onvif.org/ver10/media/wsdl"  # NOSONAR
PTZ = "http://www.onvif.org/ver20/ptz/wsdl"  # NOSONAR
SCHEMA = "http://www.onvif.org/ver10/schema"  # NOSONAR
SOAP = "http://www.w3.org/2003/05/soap-envelope"  # NOSONAR
WSS = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss"  # NOSONAR


class OnvifError(RuntimeError):
    pass


class NoOnvifAnswer(OnvifError):
    """Nothing there, or something that does not speak ONVIF."""


class LoginRejected(OnvifError):
    pass


class PtzNotAvailable(OnvifError):
    pass


class CommandRejected(OnvifError):
    pass


@dataclass(frozen=True)
class PtzTarget:
    """Where movement commands go. It stays the same until the camera is set up anew."""

    path: str
    profile_token: str


class _NoDoctype(ElementTree.TreeBuilder):
    # SOAP forbids a DOCTYPE. Without one there are no entities that could expand.
    def doctype(self, name: str, public_id: str | None, system_id: str | None) -> None:
        raise ValueError("DOCTYPE is not allowed")


def _parse(content: bytes) -> ElementTree.Element:
    return ElementTree.fromstring(content, ElementTree.XMLParser(target=_NoDoctype()))  # nosec B314


class OnvifClient:
    def __init__(self, host: str, port: int | None, username: str, password: str) -> None:
        self._host = host
        self._port = port or DEFAULT_PORT
        self._username = username
        self._password = password
        self._clock_offset = timedelta(0)

    def read_clock(self) -> None:
        """Use the time of the camera for the login: many cameras reject other times."""
        self._clock_offset = timedelta(0)
        try:
            answer = self._call(DEVICE_PATH, DEVICE, "GetSystemDateAndTime", login=False)
        except (LoginRejected, CommandRejected):
            # Some cameras want a login even here. Then the clocks have to agree already.
            return

        utc = answer.find(".//{*}UTCDateTime")
        if utc is None:
            return
        try:
            fields = [
                int(utc.findtext(path, ""))
                for path in (
                    "{*}Date/{*}Year", "{*}Date/{*}Month", "{*}Date/{*}Day",
                    "{*}Time/{*}Hour", "{*}Time/{*}Minute", "{*}Time/{*}Second",
                )
            ]  # fmt: skip
            camera_time = datetime(*fields, tzinfo=timezone.utc)
        except ValueError:
            return
        self._clock_offset = camera_time - datetime.now(timezone.utc)

    def find_ptz(self) -> PtzTarget:
        media_path, ptz_path = self._service_paths()
        if not media_path or not ptz_path:
            raise PtzNotAvailable("the camera lists no media or no PTZ service")

        profiles = self._call(media_path, MEDIA, "GetProfiles")
        for profile in profiles.iterfind(".//{*}Profiles"):
            token = profile.get("token")
            if token and profile.find("{*}PTZConfiguration") is not None:
                return PtzTarget(path=ptz_path, profile_token=token)
        raise PtzNotAvailable("no media profile with a PTZ configuration")

    def continuous_move(self, target: PtzTarget, *, pan: float, tilt: float, zoom: float) -> None:
        # Only the part that moves: cameras without zoom may reject a zoom of 0.
        if zoom:
            velocity = f'<Zoom xmlns="{SCHEMA}" x="{zoom}"/>'
        else:
            velocity = f'<PanTilt xmlns="{SCHEMA}" x="{pan}" y="{tilt}"/>'
        self._call(
            target.path,
            PTZ,
            "ContinuousMove",
            f"<ProfileToken>{escape(target.profile_token)}</ProfileToken>"
            f"<Velocity>{velocity}</Velocity>",
        )

    def stop(self, target: PtzTarget, *, zoom: bool) -> None:
        """Stop the zoom, or otherwise pan and tilt."""
        self._call(
            target.path,
            PTZ,
            "Stop",
            f"<ProfileToken>{escape(target.profile_token)}</ProfileToken>"
            f"<PanTilt>{'false' if zoom else 'true'}</PanTilt>"
            f"<Zoom>{'true' if zoom else 'false'}</Zoom>",
        )

    def _service_paths(self) -> tuple[str | None, str | None]:
        """Where the media and the PTZ service are, None for a missing one."""
        try:
            answer = self._call(
                DEVICE_PATH,
                DEVICE,
                "GetServices",
                "<IncludeCapability>false</IncludeCapability>",
            )
            addresses = {
                (service.findtext("{*}Namespace") or "").strip(): service.findtext("{*}XAddr")
                for service in answer.iterfind(".//{*}Service")
            }
        except (CommandRejected, NoOnvifAnswer):
            addresses = {}

        if not addresses:
            # Older cameras only know this call.
            answer = self._call(DEVICE_PATH, DEVICE, "GetCapabilities", "<Category>All</Category>")
            addresses = {
                MEDIA: answer.findtext(".//{*}Capabilities/{*}Media/{*}XAddr"),
                PTZ: answer.findtext(".//{*}Capabilities/{*}PTZ/{*}XAddr"),
            }
        return _path_of(addresses.get(MEDIA)), _path_of(addresses.get(PTZ))

    def _security_header(self) -> str:
        nonce = os.urandom(16)
        now = datetime.now(timezone.utc) + self._clock_offset
        # Some cameras accept only this form, not "+00:00" and no fractions of a second.
        created = now.replace(tzinfo=None).isoformat(timespec="seconds") + "Z"
        # WS-Security prescribes SHA-1. The random nonce keeps every digest different, and
        # a camera would not understand anything stronger.
        digest = hashlib.sha1(nonce + created.encode() + self._password.encode()).digest()  # NOSONAR  # nosec B324
        return (
            f'<s:Header><Security xmlns="{WSS}-wssecurity-secext-1.0.xsd"><UsernameToken>'
            f"<Username>{escape(self._username)}</Username>"
            f'<Password Type="{WSS}-username-token-profile-1.0#PasswordDigest">'
            f"{base64.b64encode(digest).decode()}</Password>"
            f'<Nonce EncodingType="{WSS}-soap-message-security-1.0#Base64Binary">'
            f"{base64.b64encode(nonce).decode()}</Nonce>"
            f'<Created xmlns="{WSS}-wssecurity-utility-1.0.xsd">{created}</Created>'
            "</UsernameToken></Security></s:Header>"
        )

    def _call(
        self, path: str, namespace: str, operation: str, arguments: str = "", *, login: bool = True
    ) -> ElementTree.Element:
        envelope = (
            '<?xml version="1.0" encoding="utf-8"?>'
            f'<s:Envelope xmlns:s="{SOAP}">{self._security_header() if login else ""}'
            f'<s:Body><{operation} xmlns="{namespace}">{arguments}</{operation}></s:Body>'
            "</s:Envelope>"
        )
        # http.client follows no redirects and uses no proxy: requests go to this camera only.
        try:
            # A name can lead to an address that is no camera, whatever it says today.
            resolve_camera_host(self._host, self._port)
            with closing(
                http.client.HTTPConnection(self._host, self._port, timeout=TIMEOUT_SECONDS)
            ) as connection:
                connection.request(
                    "POST",
                    path,
                    body=envelope.encode(),
                    headers={
                        "Content-Type": "application/soap+xml; charset=utf-8; "
                        f'action="{namespace}/{operation}"'
                    },
                )
                response = connection.getresponse()
                # A longer answer is cut off here. Then it is not valid XML any more.
                content = response.read(MAX_ANSWER_BYTES)
        except (OSError, http.client.HTTPException, ValueError) as exc:
            # ValueError: the host is something that cannot be a host name.
            raise NoOnvifAnswer(f"{operation}: {type(exc).__name__}") from None

        if response.status in (401, 403):
            raise LoginRejected(f"{operation}: HTTP {response.status}")
        try:
            body = _parse(content).find("{*}Body")
        except (ElementTree.ParseError, ValueError, LookupError):
            # LookupError: an encoding that does not exist.
            body = None
        if body is None:
            raise NoOnvifAnswer(f"{operation}: HTTP {response.status} without a SOAP answer")

        fault = body.find("{*}Fault")
        if fault is not None:
            # Cameras do not agree on the code for a wrong login, so look for the words.
            text = " ".join(fault.itertext()).lower()
            if "auth" in text or "security" in text:
                raise LoginRejected(f"{operation}: fault about the login")
            raise CommandRejected(f"{operation}: fault, HTTP {response.status}")
        return body


def _path_of(address: str | None) -> str | None:
    """The path from an address that the camera reports.

    Host and port stay those from the settings. Cameras behind a port forwarding report an
    address that is not reachable from here, and a login should not go to another machine.
    """
    if not address:
        return None
    try:
        parts = urlsplit(address.strip())
    except ValueError:
        return None
    return f"{parts.path or '/'}{'?' + parts.query if parts.query else ''}"
