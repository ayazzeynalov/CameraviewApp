"""Keeps the media server (MediaMTX) in step with the cameras in the database.

MediaMTX forgets everything it was told over its API when it restarts. So instead of
only announcing changes, sync_media_paths() compares what should be there with what is
there and repairs the difference. The status worker runs it again and again.
"""

import base64
import json
import logging
import re
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.camera import Camera
from app.services.source_service import SOURCE_TYPE_UNKNOWN, detect_source_type

logger = logging.getLogger(__name__)

# The prefix is part of the stream name, so that the public URL and the name in
# MediaMTX are the same and no proxy has to rewrite redirects.
PATH_PREFIX = "hls/camera-"


# What this process last told the media server, by path.
_sent_sources: dict[str, str] = {}


class MediaServerError(RuntimeError):
    pass


def media_path(camera_id: int) -> str:
    return f"{PATH_PREFIX}{camera_id}"


def _call_api(method: str, endpoint: str, body: dict | None = None) -> dict:
    settings = get_settings()
    credentials = f"{settings.media_api_username}:{settings.media_api_password}"
    request = Request(
        f"{settings.media_api_url.rstrip('/')}/v3/config/paths/{endpoint}",
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Authorization": f"Basic {base64.b64encode(credentials.encode()).decode()}",
            "Content-Type": "application/json",
        },
    )
    try:
        # The address comes from the configuration, not from a user.
        with urlopen(request, timeout=5) as response:  # nosec B310
            content = response.read()
    except HTTPError as exc:
        # The request may contain a camera password, so only the answer is reported.
        raise MediaServerError(f"{method} {endpoint}: HTTP {exc.code}") from None
    except OSError as exc:
        raise MediaServerError(f"media server is not reachable ({exc})") from None
    return json.loads(content) if content else {}


def _wanted_paths(db: Session) -> dict[str, dict]:
    cameras = db.scalars(select(Camera).where(Camera.is_active.is_(True))).all()
    return {
        # On demand: the camera is contacted only while somebody is watching.
        media_path(camera.id): {"source": camera.rtsp_url, "sourceOnDemand": True}
        for camera in cameras
        if detect_source_type(camera.rtsp_url) != SOURCE_TYPE_UNKNOWN
    }


def _existing_paths() -> dict[str, dict]:
    paths: dict[str, dict] = {}
    page = 0
    while True:
        result = _call_api("GET", f"list?itemsPerPage=100&page={page}")
        for item in result.get("items") or []:
            if item["name"].startswith(PATH_PREFIX):
                paths[item["name"]] = item
        page += 1
        if page >= result.get("pageCount", 0):
            return paths


def _without_login(address: str) -> str:
    # MediaMTX hides the login of a source in its answers, so it cannot be compared.
    return re.sub(r"^([a-z]+://)[^/@]*@", r"\1", address)


def _is_current(name: str, wanted: dict, existing: dict) -> bool:
    if existing.get("sourceOnDemand") != wanted["sourceOnDemand"]:
        return False
    if _without_login(existing.get("source", "")) != _without_login(wanted["source"]):
        return False
    # A changed password shows only in what this process sent before. After a restart it
    # does not know, and sends everything once more.
    return _sent_sources.get(name) == wanted["source"]


def sync_media_paths(db: Session) -> dict[str, int]:
    """Make the media server serve exactly the active cameras. Returns what changed."""
    changes = {"added": 0, "updated": 0, "removed": 0}
    if not get_settings().media_api_url:
        return changes

    wanted = _wanted_paths(db)
    existing = _existing_paths()

    for name in existing.keys() - wanted.keys():
        _call_api("DELETE", f"delete/{quote(name)}")
        _sent_sources.pop(name, None)
        changes["removed"] += 1

    for name, config in wanted.items():
        if name not in existing:
            _call_api("POST", f"add/{quote(name)}", config)
            changes["added"] += 1
        elif not _is_current(name, config, existing[name]):
            _call_api("PATCH", f"patch/{quote(name)}", config)
            changes["updated"] += 1
        _sent_sources[name] = config["source"]

    if any(changes.values()):
        logger.info("Media server synchronized: %s", changes)
    return changes


def try_sync_media_paths(db: Session) -> None:
    """For request handlers: a missing media server must not block saving a camera."""
    try:
        sync_media_paths(db)
    except MediaServerError as exc:
        logger.warning("Media server not updated, the status worker will retry: %s", exc)
