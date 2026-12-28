import logging
import threading
import time

from app.core.crypto import decrypt_value
from app.models.camera import Camera
from app.services.onvif_service import (
    CommandRejected,
    LoginRejected,
    NoOnvifAnswer,
    OnvifClient,
    OnvifError,
    PtzNotAvailable,
    PtzTarget,
)

logger = logging.getLogger(__name__)

# ONVIF speeds run from -1 to 1. One command is a short step, not a journey.
SPEED = 0.5
MOVE_SECONDS = 0.5

# action: (pan, tilt, zoom, what the user reads afterwards)
MOVES = {
    "up": (0, SPEED, 0, "Moved up."),
    "down": (0, -SPEED, 0, "Moved down."),
    "left": (-SPEED, 0, 0, "Moved left."),
    "right": (SPEED, 0, 0, "Moved right."),
    "zoom-in": (0, 0, SPEED, "Zoomed in."),
    "zoom-out": (0, 0, -SPEED, "Zoomed out."),
}

NOT_CONFIGURED = "PTZ is not set up for this camera. Add the ONVIF host, username and password."
PASSWORD_UNREADABLE = "The stored ONVIF password cannot be read. Please enter it again."
BUSY = "The camera is still moving. Try again in a moment."
STOP_NOT_CONFIRMED = "The camera moved, but did not confirm that it stopped."
MESSAGES = {
    NoOnvifAnswer: (
        "No ONVIF answer from the camera. Check that it is switched on "
        "and that the ONVIF host and port are right."
    ),
    LoginRejected: (
        "The camera rejected the login. Check the ONVIF username and password, "
        "and that this user may move the camera."
    ),
    PtzNotAvailable: "This camera does not offer pan, tilt or zoom.",
    CommandRejected: "The camera did not accept this movement. It may not support it.",
}

# Per process. Another process asks the camera once more, which does no harm.
_lock = threading.Lock()
_moving: set[tuple[str, int | None]] = set()
_targets: dict[tuple[str, int | None], PtzTarget] = {}


def _stop(client: OnvifClient, target: PtzTarget, *, zoom: bool) -> bool:
    for _ in range(2):
        try:
            client.stop(target, zoom=zoom)
            return True
        except LoginRejected as exc:
            # Cameras lock an account after too many wrong logins, so do not insist.
            logger.warning("PTZ stop failed: %s", exc)
            return False
        except OnvifError as exc:
            logger.warning("PTZ stop failed: %s", exc)
    return False


def _move(client: OnvifClient, target: PtzTarget, *, pan: float, tilt: float, zoom: float) -> bool:
    """One short step. Returns whether the camera confirmed the stop."""
    try:
        client.continuous_move(target, pan=pan, tilt=tilt, zoom=zoom)
        time.sleep(MOVE_SECONDS)
    finally:
        # Also after an error: the camera may be moving although its answer got lost.
        stopped = _stop(client, target, zoom=bool(zoom))
    return stopped


def run_ptz_action(camera: Camera, action: str) -> tuple[bool, str]:
    """Move a camera a little. Returns whether it worked and a message for the user."""
    if not camera.onvif_host or not camera.onvif_username or not camera.onvif_password_encrypted:
        return False, NOT_CONFIGURED
    password = decrypt_value(camera.onvif_password_encrypted)
    if not password:
        return False, PASSWORD_UNREADABLE

    pan, tilt, zoom, done = MOVES[action]
    key = (camera.onvif_host, camera.onvif_port)

    # Two commands at once would stop each other halfway.
    with _lock:
        if key in _moving:
            return False, BUSY
        _moving.add(key)

    try:
        client = OnvifClient(
            camera.onvif_host, camera.onvif_port, camera.onvif_username, password
        )
        client.read_clock()
        # Asking for services and profiles is slow on some cameras, so keep the result.
        target = _targets.get(key) or client.find_ptz()
        _targets[key] = target
        stopped = _move(client, target, pan=pan, tilt=tilt, zoom=zoom)
    except OnvifError as exc:
        # The next attempt starts from the beginning, in case the camera was set up anew.
        _targets.pop(key, None)
        logger.warning("PTZ %s failed for camera %s: %s", action, camera.id, exc)
        return False, MESSAGES[type(exc)]
    finally:
        with _lock:
            _moving.discard(key)

    return (True, done) if stopped else (False, STOP_NOT_CONFIRMED)
