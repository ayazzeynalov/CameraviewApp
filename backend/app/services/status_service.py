import asyncio
import logging
import socket
from datetime import datetime, timezone
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.metrics import LAST_BACKUP, record_camera_check
from app.db.session import SessionLocal
from app.models.activity_event import ActivityEvent
from app.models.camera import Camera
from app.models.camera_status import CameraStatus
from app.services.activity_service import log_event
from app.services.media_service import try_sync_media_paths
from app.services.notify_service import notify
from app.services.source_service import (
    SOURCE_TYPE_HLS,
    SOURCE_TYPE_RTSP,
    detect_source_type,
)


STATUS_ONLINE = "online"
STATUS_OFFLINE = "offline"
STATUS_UNKNOWN = "unknown"
STATUS_INACTIVE = "inactive"
STATUS_ERROR = "error"

logger = logging.getLogger(__name__)


def _truncate_details(details: str | None, *, limit: int = 255) -> str | None:
    if details is None:
        return None
    clean = details.strip()
    if not clean:
        return None
    if len(clean) <= limit:
        return clean
    return f"{clean[:limit - 3]}..."


def _is_rtsp_reachable(rtsp_url: str, timeout_seconds: float = 2.0) -> tuple[bool, str | None]:
    parsed = urlparse(rtsp_url)
    host = parsed.hostname
    port = parsed.port or 554

    if not host:
        return False, "Invalid RTSP URL"

    try:
        with socket.create_connection((host, port), timeout=timeout_seconds):
            return True, f"RTSP reachable at {host}:{port}"
    except OSError as exc:
        return False, f"RTSP unreachable at {host}:{port} ({exc})"


def _is_hls_reachable(hls_url: str, timeout_seconds: float = 4.0) -> tuple[bool, str | None]:
    parsed = urlparse(hls_url)
    if parsed.scheme not in {"http", "https"}:
        return False, "Invalid HLS URL scheme"
    if not parsed.netloc:
        return False, "Invalid HLS URL host"

    try:
        head_request = Request(hls_url, method="HEAD")
        with urlopen(head_request, timeout=timeout_seconds) as response:
            status_code = response.status
    except Exception:
        try:
            # Some HLS servers reject HEAD requests.
            get_request = Request(
                hls_url,
                method="GET",
                headers={"Range": "bytes=0-1024"},
            )
            with urlopen(get_request, timeout=timeout_seconds) as response:
                status_code = response.status
        except Exception as exc:
            return False, f"HLS endpoint unreachable ({exc})"

    if 200 <= status_code < 400:
        return True, f"HLS endpoint reachable (HTTP {status_code})"

    return False, f"HLS endpoint returned HTTP {status_code}"


def get_or_create_status(db: Session, camera_id: int) -> CameraStatus:
    status_obj = db.scalar(select(CameraStatus).where(CameraStatus.camera_id == camera_id))
    if status_obj:
        return status_obj

    status_obj = CameraStatus(
        camera_id=camera_id,
        status=STATUS_UNKNOWN,
        last_checked_at=datetime.now(timezone.utc),
        details="Awaiting first status check",
    )
    db.add(status_obj)
    db.flush()
    return status_obj


def _determine_camera_status(camera: Camera) -> tuple[str, str]:
    if not camera.is_active:
        return STATUS_INACTIVE, "Camera is inactive"

    source_type = detect_source_type(camera.rtsp_url)
    if source_type == SOURCE_TYPE_RTSP:
        reachable, details = _is_rtsp_reachable(camera.rtsp_url)
        return STATUS_ONLINE if reachable else STATUS_OFFLINE, details or "RTSP status unknown"

    if source_type == SOURCE_TYPE_HLS:
        reachable, details = _is_hls_reachable(camera.rtsp_url)
        return STATUS_ONLINE if reachable else STATUS_OFFLINE, details or "HLS status unknown"

    return (
        STATUS_ERROR,
        "Unsupported source URL. Use rtsp://... or http(s)://...m3u8",
    )


def refresh_camera_status(db: Session, camera: Camera, *, emit_events: bool = True) -> CameraStatus:
    status_obj = get_or_create_status(db=db, camera_id=camera.id)

    previous_status = status_obj.status
    status_value, details = _determine_camera_status(camera)

    status_obj.status = status_value
    status_obj.details = _truncate_details(details)
    status_obj.last_checked_at = datetime.now(timezone.utc)

    if emit_events and previous_status != status_value:
        severity = "warning" if status_value in {STATUS_OFFLINE, STATUS_ERROR} else "info"
        log_event(
            db,
            event_type="camera.status_changed",
            severity=severity,
            message=f"{camera.name} status changed: {previous_status} -> {status_value}",
            details=status_obj.details,
            camera_id=camera.id,
        )
        # Not for a new camera, whose first result is no news.
        if {previous_status, status_value} == {STATUS_ONLINE, STATUS_OFFLINE}:
            notify("Camera", f"{camera.name} is {status_value}.")

    db.add(status_obj)
    db.flush()
    return status_obj


def ensure_status_rows_for_all_cameras(db: Session) -> None:
    cameras = db.scalars(select(Camera)).all()
    for camera in cameras:
        get_or_create_status(db=db, camera_id=camera.id)


def _last_backup_time(db: Session) -> float:
    # The backup job writes this entry after it has restored the new backup once.
    newest = db.scalar(
        select(func.max(ActivityEvent.created_at)).where(ActivityEvent.event_type == "backup.created")
    )
    return newest.timestamp() if newest else 0


def _poll_camera_status_once() -> None:
    with SessionLocal() as db:
        cameras = db.scalars(select(Camera).where(Camera.is_active.is_(True))).all()
        states = {}
        for camera in cameras:
            status_obj = refresh_camera_status(db=db, camera=camera, emit_events=True)
            states[(camera.id, camera.name)] = status_obj.status == STATUS_ONLINE
        db.commit()
        record_camera_check(states)
        LAST_BACKUP.set(_last_backup_time(db))
        try_sync_media_paths(db)


async def poll_camera_status_loop() -> None:
    settings = get_settings()
    while True:
        try:
            # Run blocking DB/socket checks in a worker thread to avoid blocking the event loop.
            await asyncio.to_thread(_poll_camera_status_once)
        except Exception:
            # Keep polling alive even if one iteration fails.
            logger.exception("Camera status polling iteration failed")

        await asyncio.sleep(settings.camera_status_check_interval_seconds)
