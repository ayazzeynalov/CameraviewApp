"""Checks the ONVIF service of the virtual camera with an independent client.

The backend has its own small client. If the camera misunderstood ONVIF in the same way,
the two would still get along. onvif-zeep-async knows the official WSDL files, so it notices.
It is not part of any image. With the camera running on port 8000 of this computer:

    docker run --rm -v "$PWD/tools/demo-camera/check_onvif.py:/check.py:ro" python:3.12-slim \
        sh -c "pip install -q onvif-zeep-async==4.3.0 && python /check.py host.docker.internal"
"""

import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from lxml import etree
from onvif import ONVIFCamera
from onvif.settings import DEFAULT_SETTINGS
from zeep.wsse.username import UsernameToken

# Report answers that do not fit the WSDL instead of reading over them.
DEFAULT_SETTINGS.strict = True


async def connect(host: str, port: int, password: str = "demo") -> ONVIFCamera:
    # nat_override: keep using this host, also if the camera reports another address.
    camera = ONVIFCamera(host, port, "camera", password, adjust_time=True, nat_override=True)
    await camera.update_xaddrs()
    return camera


async def check_moves(camera: ONVIFCamera) -> None:
    media = await camera.create_media_service()
    profile = next(p for p in await media.GetProfiles() if p.PTZConfiguration)
    ptz = await camera.create_ptz_service()

    async def position() -> tuple[float, float, float]:
        status = await ptz.GetStatus({"ProfileToken": profile.token})
        return status.Position.PanTilt.x, status.Position.PanTilt.y, status.Position.Zoom.x

    # Zoom first and out again at the end, so that the view ends where it began.
    for name, velocity, axis, sign in (
        ("zoom in", {"Zoom": {"x": 0.5}}, 2, 1),
        ("left", {"PanTilt": {"x": -0.5, "y": 0}}, 0, -1),
        ("right", {"PanTilt": {"x": 0.5, "y": 0}}, 0, 1),
        ("up", {"PanTilt": {"x": 0, "y": 0.5}}, 1, 1),
        ("down", {"PanTilt": {"x": 0, "y": -0.5}}, 1, -1),
        ("zoom out", {"Zoom": {"x": -0.5}}, 2, -1),
    ):
        before = await position()
        await ptz.ContinuousMove({"ProfileToken": profile.token, "Velocity": velocity})
        await asyncio.sleep(0.5)
        await ptz.Stop({"ProfileToken": profile.token, "PanTilt": True, "Zoom": True})
        after = await position()
        await asyncio.sleep(0.3)
        assert await position() == after, f"{name}: the camera did not stop"
        assert (after[axis] - before[axis]) * sign > 0.1, f"{name}: {before} -> {after}"
        print(f"{name}: {before} -> {after}")


async def check_wrong_password(host: str, port: int) -> None:
    camera = await connect(host, port, password="wrong")
    try:
        media = await camera.create_media_service()
        await media.GetProfiles()
    except Exception as exc:
        assert "NotAuthorized" in str(getattr(exc, "subcodes", "")) or "auth" in str(exc), exc
        print("wrong password: refused")
    else:
        raise AssertionError("a wrong password was accepted")
    finally:
        await camera.close()


def login_accepted(host: str, port: int, *, digest: bool = True, **token) -> bool:
    """Send a request with a hand-made login, which the library does not allow."""
    envelope = etree.fromstring(
        '<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"><s:Header/><s:Body>'
        '<GetProfiles xmlns="http://www.onvif.org/ver10/media/wsdl"/></s:Body></s:Envelope>'
    )
    login = UsernameToken("camera", "demo", use_digest=digest, zulu_timestamp=True, **token)
    login.apply(envelope, {})
    # A tool for developers: whoever starts it chooses the address.
    address = f"http://{host}:{port}/onvif/media_service"  # NOSONAR
    request = Request(address, data=etree.tostring(envelope))  # NOSONAR
    try:
        with urlopen(request, timeout=5):  # NOSONAR  # nosec B310
            return True
    except HTTPError as exc:
        assert b"NotAuthorized" in exc.read()
        return False


def check_login_rules(host: str, port: int, clock_offset: timedelta) -> None:
    now = datetime.now(timezone.utc).replace(tzinfo=None) + clock_offset
    nonce = os.urandom(16).hex()
    assert login_accepted(host, port, nonce=nonce, created=now), "a good login was refused"
    assert not login_accepted(host, port, nonce=nonce, created=now), "a login worked twice"
    for minutes in (-2, 2):
        created = now + timedelta(minutes=minutes)
        assert not login_accepted(host, port, created=created), f"{minutes} minutes were accepted"
    assert not login_accepted(host, port, digest=False), "a password in plain text was accepted"
    print("repeated login, wrong time, plain text password: refused")


async def main() -> None:
    host = sys.argv[1] if len(sys.argv) > 1 else "localhost"
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 8000
    camera = await connect(host, port)
    try:
        await check_moves(camera)
    finally:
        await camera.close()
    await check_wrong_password(host, port)
    check_login_rules(host, port, camera.dt_diff)
    print("All checks passed.")


if __name__ == "__main__":
    asyncio.run(main())
