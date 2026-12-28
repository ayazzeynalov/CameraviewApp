"""Reads the cameras for the motion detector and reacts when something moves."""

import logging
import subprocess
import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.metrics import MOTION_EVENTS, MOTION_WATCHING
from app.db.session import SessionLocal
from app.models.activity_event import ActivityEvent
from app.models.camera import Camera
from app.services.activity_service import log_event
from app.services.media_service import media_path
from app.services.motion_service import FRAME_SIZE, FRAMES_PER_SECOND, HEIGHT, WIDTH, MotionDetector
from app.services.notify_service import notify
from app.services.snapshot_service import SnapshotCaptureError, take_snapshot

logger = logging.getLogger(__name__)

CAMERA_LIST_SECONDS = 15
RECONNECT_SECONDS = 10
# One event per minute and camera is enough, even at a garden party.
EVENT_PAUSE = timedelta(seconds=60)
# While the camera turns, the whole picture moves.
PTZ_PAUSE = timedelta(seconds=8)


def stream_address(camera_id: int) -> str:
    # Through the media server: the camera sees one connection, however many are watching.
    return f"{get_settings().media_rtsp_url}/{media_path(camera_id)}"


def handle_motion(db: Session, camera_id: int, *, now: datetime | None = None) -> bool:
    """Record the motion, unless there is a reason to ignore it."""
    now = now or datetime.now(timezone.utc)
    camera = db.get(Camera, camera_id)
    if camera is None:
        return False

    recent = db.scalar(
        select(ActivityEvent.id)
        .where(
            ActivityEvent.camera_id == camera_id,
            (
                (ActivityEvent.event_type == "camera.motion")
                & (ActivityEvent.created_at > now - EVENT_PAUSE)
            )
            | (
                ActivityEvent.event_type.startswith("camera.ptz.")
                & (ActivityEvent.created_at > now - PTZ_PAUSE)
            ),
        )
        .limit(1)
    )
    if recent:
        return False

    details = None
    try:
        take_snapshot(db, camera, trigger="motion", source_url=stream_address(camera_id))
    except SnapshotCaptureError as exc:
        # The event matters more than its picture.
        details = str(exc)
    log_event(
        db,
        event_type="camera.motion",
        message=f"Motion at '{camera.name}'",
        details=details,
        camera_id=camera_id,
    )
    db.commit()
    MOTION_EVENTS.labels(camera=camera.name).inc()
    notify("Motion", f"Something moves at {camera.name}.")
    return True


class CameraWatcher(threading.Thread):
    def __init__(self, camera_id: int, name: str) -> None:
        super().__init__(name=f"motion-{camera_id}", daemon=True)
        self._camera_id = camera_id
        self._camera_name = name
        self._stop_requested = threading.Event()
        self._reader: subprocess.Popen | None = None

    def stop(self) -> None:
        self._stop_requested.set()
        if self._reader:
            self._reader.terminate()

    def run(self) -> None:
        while not self._stop_requested.is_set():
            try:
                self._watch()
            except Exception:
                logger.exception("Motion detection failed for camera %s", self._camera_id)
            MOTION_WATCHING.labels(camera=self._camera_name).set(0)
            self._stop_requested.wait(RECONNECT_SECONDS)

    def _watch(self) -> None:
        self._reader = subprocess.Popen(
            [
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
                "-rtsp_transport", "tcp", "-timeout", "10000000",
                "-i", stream_address(self._camera_id),
                "-an", "-vf", f"fps={FRAMES_PER_SECOND},scale={WIDTH}:{HEIGHT}:flags=area,format=gray",
                "-threads", "1", "-f", "rawvideo", "-",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )  # fmt: skip
        detector = MotionDetector()
        try:
            while not self._stop_requested.is_set():
                frame = self._reader.stdout.read(FRAME_SIZE)
                if len(frame) < FRAME_SIZE:
                    # The camera is gone. run() tries again.
                    return
                MOTION_WATCHING.labels(camera=self._camera_name).set(1)
                if detector.feed(frame):
                    with SessionLocal() as db:
                        handle_motion(db, self._camera_id)
        finally:
            self._reader.kill()
            self._reader.wait()


def _wanted_cameras() -> dict[int, str]:
    with SessionLocal() as db:
        rows = db.execute(
            select(Camera.id, Camera.name).where(
                Camera.is_active.is_(True), Camera.motion_detection.is_(True)
            )
        )
        return {camera_id: name for camera_id, name in rows}


def watch_cameras(stop: threading.Event) -> None:
    """Keep one watcher per camera with motion detection until stop is set."""
    watchers: dict[int, CameraWatcher] = {}
    while not stop.is_set():
        try:
            wanted = _wanted_cameras()
        except Exception:
            # Keep the present watchers, for example while the database restarts.
            logger.exception("Could not read the list of cameras")
        else:
            for camera_id in watchers.keys() - wanted.keys():
                logger.info("Motion detection off for camera %s", camera_id)
                watchers.pop(camera_id).stop()
            for camera_id in wanted.keys() - watchers.keys():
                logger.info("Motion detection on for camera %s", camera_id)
                watchers[camera_id] = CameraWatcher(camera_id, wanted[camera_id])
                watchers[camera_id].start()
        stop.wait(CAMERA_LIST_SECONDS)

    for watcher in watchers.values():
        watcher.stop()
