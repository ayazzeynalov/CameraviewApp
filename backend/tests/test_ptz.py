import logging
import socket
from datetime import timedelta

import pytest

from app.core.deps import get_current_user
from app.main import app
from app.models.user import User
from app.services import onvif_service, ptz_service
from tests.fake_camera import PASSWORD, USERNAME, FakeCamera, fault


@pytest.fixture(autouse=True)
def quick_and_clean(monkeypatch, loopback_allowed):
    monkeypatch.setattr(ptz_service, "MOVE_SECONDS", 0)
    monkeypatch.setattr(onvif_service, "TIMEOUT_SECONDS", 1)
    ptz_service._targets.clear()


@pytest.fixture
def camera():
    camera = FakeCamera()
    yield camera
    camera.close()


@pytest.fixture
def api(client):
    # The login has its own tests, and hashing passwords is slow.
    app.dependency_overrides[get_current_user] = lambda: User(id=1, username="test")
    return client


def add_camera(api, **onvif) -> int:
    response = api.post(
        "/api/cameras", json={"name": "Yard", "room": "Garden", "rtsp_url": "rtsp://x/y", **onvif}
    )
    return response.json()["id"]


@pytest.fixture
def move(api, camera):
    """Sends a command over the API to a camera with the right settings."""
    camera_id = add_camera(
        api,
        onvif_host="127.0.0.1",
        onvif_port=camera.port,
        onvif_username=USERNAME,
        onvif_password=PASSWORD,
    )

    def send(action: str) -> dict:
        response = api.post(f"/api/cameras/{camera_id}/ptz/{action}")
        assert response.status_code == 200
        return response.json()

    return send


@pytest.mark.parametrize(
    ("action", "element", "speed"),
    [
        ("left", "PanTilt", {"x": "-0.5", "y": "0"}),
        ("right", "PanTilt", {"x": "0.5", "y": "0"}),
        ("up", "PanTilt", {"x": "0", "y": "0.5"}),
        ("down", "PanTilt", {"x": "0", "y": "-0.5"}),
        ("zoom-in", "Zoom", {"x": "0.5"}),
        ("zoom-out", "Zoom", {"x": "-0.5"}),
    ],
)
def test_move_and_stop(move, camera, action, element, speed):
    result = move(action)

    assert result["accepted"] is True
    # The addresses come from the camera, except for the host, which was wrong there.
    assert camera.calls == [
        ("/onvif/device_service", "GetSystemDateAndTime"),
        ("/onvif/device_service", "GetServices"),
        ("/onvif/media", "GetProfiles"),
        ("/onvif/ptz", "ContinuousMove"),
        ("/onvif/ptz", "Stop"),
    ]
    request = camera.request("ContinuousMove")
    assert request.findtext("{*}ProfileToken") == "ptz & main"
    velocity = request.find("{*}Velocity")
    assert [(part.tag.rpartition("}")[2], part.attrib) for part in velocity] == [(element, speed)]
    stop = camera.request("Stop")
    assert stop.findtext("{*}PanTilt") == ("true" if element == "PanTilt" else "false")
    assert stop.findtext("{*}Zoom") == ("true" if element == "Zoom" else "false")


def test_second_command_does_not_ask_for_the_profile_again(move, camera):
    move("left")
    camera.calls.clear()

    assert move("left")["accepted"] is True
    assert camera.names() == ["GetSystemDateAndTime", "ContinuousMove", "Stop"]


@pytest.mark.parametrize("hours", [-5, 5])
def test_camera_with_a_wrong_clock(move, camera, hours):
    camera.clock_offset = timedelta(hours=hours)

    assert move("left")["accepted"] is True


def test_camera_that_wants_a_login_even_for_its_clock(move, camera):
    camera.answers["GetSystemDateAndTime"] = 401, b""

    assert move("left")["accepted"] is True


def test_older_camera_without_get_services(move, camera):
    camera.answers["GetServices"] = fault("ter:ActionNotSupported", "Unknown action")
    camera.answers["GetCapabilities"] = 200, (
        "<tds:GetCapabilitiesResponse><tds:Capabilities>"
        "<tt:Media><tt:XAddr>http://192.0.2.1/m</tt:XAddr></tt:Media>"
        "<tt:PTZ><tt:XAddr>http://192.0.2.1/p?channel=1</tt:XAddr></tt:PTZ>"
        "</tds:Capabilities></tds:GetCapabilitiesResponse>"
    )

    assert move("left")["accepted"] is True
    assert camera.calls[-1] == ("/p?channel=1", "Stop")


def test_wrong_password(api, camera, caplog):
    caplog.set_level(logging.DEBUG)
    camera_id = add_camera(
        api,
        onvif_host="127.0.0.1",
        onvif_port=camera.port,
        onvif_username=USERNAME,
        onvif_password="wrong-secret",
    )

    result = api.post(f"/api/cameras/{camera_id}/ptz/left").json()

    assert result["accepted"] is False
    assert result["message"] == ptz_service.MESSAGES[onvif_service.LoginRejected]
    # One attempt only: cameras lock an account after too many wrong logins.
    assert camera.names() == ["GetSystemDateAndTime", "GetServices"]
    events = api.get("/api/events/recent").text
    for place in (str(result), events, caplog.text):
        assert "wrong-secret" not in place


def test_camera_that_is_not_there(api):
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        port = unused.getsockname()[1]
        camera_id = add_camera(
            api, onvif_host="127.0.0.1", onvif_port=port, onvif_username="u", onvif_password="p"
        )
        result = api.post(f"/api/cameras/{camera_id}/ptz/left").json()

    assert result["accepted"] is False
    assert result["message"] == ptz_service.MESSAGES[onvif_service.NoOnvifAnswer]


@pytest.mark.parametrize("host", ["http://192.0.2.1", "bad\nhost", "x" * 70, "a b"])
def test_host_that_cannot_be_one(host):
    client = onvif_service.OnvifClient(host, 80, "u", "p")

    with pytest.raises(onvif_service.NoOnvifAnswer):
        client.read_clock()


def test_camera_without_ptz_service(move, camera):
    camera.has_ptz = False

    result = move("left")

    assert result["accepted"] is False
    assert result["message"] == ptz_service.MESSAGES[onvif_service.PtzNotAvailable]
    assert "ContinuousMove" not in camera.names()


def test_camera_without_ptz_profile(move, camera):
    camera.answers["GetProfiles"] = 200, (
        '<trt:GetProfilesResponse><trt:Profiles token="a"/></trt:GetProfilesResponse>'
    )

    assert move("left")["message"] == ptz_service.MESSAGES[onvif_service.PtzNotAvailable]


def test_not_configured(api):
    camera_id = add_camera(api)

    result = api.post(f"/api/cameras/{camera_id}/ptz/left").json()

    assert result["accepted"] is False
    assert result["message"] == ptz_service.NOT_CONFIGURED


@pytest.mark.parametrize(
    "answer",
    [
        fault("ter:InvalidArgVal", f"no such speed {PASSWORD} at 192.0.2.1"),
        (500, b"<html>internal error</html>"),
        (200, b""),
    ],
)
def test_stop_is_sent_after_a_failed_move(move, camera, caplog, answer):
    caplog.set_level(logging.DEBUG)
    camera.answers["ContinuousMove"] = answer

    result = move("left")

    assert result["accepted"] is False
    assert camera.names()[-2:] == ["ContinuousMove", "Stop"]
    # What the camera wrote is not repeated, whatever it is.
    assert PASSWORD not in caplog.text + str(result)
    assert "192.0.2.1" not in caplog.text + str(result)


def test_stop_is_tried_twice_and_a_missing_one_is_reported(move, camera):
    camera.answers["Stop"] = 500, b""

    result = move("left")

    assert result["accepted"] is False
    assert result["message"] == ptz_service.STOP_NOT_CONFIRMED
    assert camera.names()[-3:] == ["ContinuousMove", "Stop", "Stop"]


def test_only_one_command_at_a_time(move, camera, monkeypatch):
    during_the_move = []

    def second_command(_seconds: float) -> None:
        monkeypatch.setattr(ptz_service.time, "sleep", lambda _: None)
        during_the_move.append(move("right"))

    monkeypatch.setattr(ptz_service.time, "sleep", second_command)

    assert move("left")["accepted"] is True
    assert during_the_move[0]["accepted"] is False
    assert during_the_move[0]["message"] == ptz_service.BUSY
    assert camera.names().count("ContinuousMove") == 1
    # Afterwards, the camera is free again.
    assert move("right")["accepted"] is True


def test_entities_are_not_expanded(move, camera):
    camera.answers["GetProfiles"] = 200, (
        b'<!DOCTYPE x [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]>'
        b"<Envelope><Body>&b;</Body></Envelope>"
    )

    assert move("left")["message"] == ptz_service.MESSAGES[onvif_service.NoOnvifAnswer]


def test_very_long_answers_are_refused(move, camera, monkeypatch):
    monkeypatch.setattr(onvif_service, "MAX_ANSWER_BYTES", 2000)
    camera.answers["GetProfiles"] = 200, "<x/>" * 1000

    assert move("left")["message"] == ptz_service.MESSAGES[onvif_service.NoOnvifAnswer]
