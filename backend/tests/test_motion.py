import random
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.activity_event import ActivityEvent
from app.models.camera import Camera
from app.models.snapshot import Snapshot
from app.services import cleanup_service, motion_watcher, notify_service
from app.services.motion_service import FRAME_SIZE, FRAMES_PER_SECOND, WIDTH, MotionDetector
from app.services.snapshot_service import SnapshotCaptureError

QUIET = bytes([100]) * FRAME_SIZE
NOW = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)


def picture(x=None, width=3, height=7, level=100, person=180):
    points = bytearray([level]) * FRAME_SIZE
    if x is not None:
        for row in range(20, 20 + height):
            for column in range(x, min(x + width, WIDTH)):
                points[row * WIDTH + column] = person
    return bytes(points)


def feed(detector, frames):
    return sum(detector.feed(frame) for frame in frames)


def seconds(count):
    return int(count * FRAMES_PER_SECOND)


def test_a_person_walking_by_is_one_event():
    detector = MotionDetector()
    feed(detector, [QUIET] * seconds(5))

    assert feed(detector, [picture(x) for x in range(0, 60, 2)]) == 1


def test_after_a_quiet_time_the_next_person_counts_again():
    detector = MotionDetector()
    walk = [picture(x) for x in range(0, 60, 2)]

    assert feed(detector, [QUIET] * 20 + walk + [QUIET] * seconds(12) + walk) == 2


def test_a_still_picture_with_sensor_noise_is_quiet():
    detector, noise = MotionDetector(), random.Random(1)
    frames = [bytes(100 + round(noise.gauss(0, 3)) for _ in range(FRAME_SIZE)) for _ in range(seconds(60))]

    assert feed(detector, frames) == 0


def test_one_broken_frame_is_ignored():
    assert feed(MotionDetector(), [QUIET] * 20 + [picture(10, width=20)] + [QUIET] * 20) == 0


def test_switching_the_light_is_not_motion():
    assert feed(MotionDetector(), [QUIET] * 20 + [picture(level=30)] * seconds(30)) == 0


def test_something_left_behind_becomes_background():
    detector = MotionDetector()
    parked_car = picture(10, width=8)
    feed(detector, [QUIET] * 20 + [parked_car] * seconds(90))

    # It neither blocks new events nor raises them again and again.
    assert feed(detector, [parked_car] * seconds(60)) == 0


@pytest.mark.parametrize("size", [0, FRAME_SIZE - 1, FRAME_SIZE + 1])
def test_a_frame_of_the_wrong_size_is_refused(size):
    with pytest.raises(ValueError):
        MotionDetector().feed(bytes(size))


@pytest.fixture
def db():
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(Camera(id=1, name="Door", room="Hall", rtsp_url="rtsp://10.0.0.5/x", motion_detection=True))
        session.commit()
        yield session


@pytest.fixture
def messages(monkeypatch):
    sent = []
    monkeypatch.setattr(motion_watcher, "notify", lambda title, text: sent.append(text))
    monkeypatch.setattr(motion_watcher, "take_snapshot", lambda *args, **kwargs: None)
    return sent


def add_event(db, event_type, seconds_ago):
    db.add(
        ActivityEvent(
            event_type=event_type,
            severity="info",
            message="x",
            camera_id=1,
            created_at=NOW - timedelta(seconds=seconds_ago),
        )
    )
    db.commit()


def test_motion_is_recorded_and_reported(db, messages):
    assert motion_watcher.handle_motion(db, 1, now=NOW)

    assert db.scalar(select(ActivityEvent.message)) == "Motion at 'Door'"
    assert messages == ["Something moves at Door."]


@pytest.mark.parametrize(
    ("event_type", "seconds_ago", "recorded"),
    [
        ("camera.motion", 30, False),
        ("camera.motion", 61, True),
        ("camera.ptz.left", 3, False),
        ("camera.ptz.left", 20, True),
        ("camera.updated", 1, True),
    ],
)
def test_motion_is_ignored_shortly_after_these_events(db, messages, event_type, seconds_ago, recorded):
    add_event(db, event_type, seconds_ago)

    assert motion_watcher.handle_motion(db, 1, now=NOW) is recorded


def test_motion_is_recorded_even_without_a_picture(db, messages, monkeypatch):
    def fail(*args, **kwargs):
        raise SnapshotCaptureError("Snapshot capture timed out.")

    monkeypatch.setattr(motion_watcher, "take_snapshot", fail)

    assert motion_watcher.handle_motion(db, 1, now=NOW)
    assert db.scalar(select(ActivityEvent.details)) == "Snapshot capture timed out."


def test_motion_of_a_deleted_camera_is_ignored(db, messages):
    assert not motion_watcher.handle_motion(db, 99, now=NOW)


def test_only_automatic_pictures_are_limited(db, monkeypatch, tmp_path):
    monkeypatch.setattr(cleanup_service.get_settings(), "motion_snapshot_limit", 2)
    for number, trigger in enumerate(["manual", "motion", "motion", "motion"]):
        file = tmp_path / f"camera_1_{number}.jpg"
        file.write_bytes(b"x")
        db.add(Snapshot(camera_id=1, file_path=str(file), trigger=trigger, created_at=NOW + timedelta(minutes=number)))
    db.commit()

    cleanup_service.limit_motion_snapshots(db)

    assert sorted(file.name for file in tmp_path.iterdir()) == ["camera_1_0.jpg", "camera_1_2.jpg", "camera_1_3.jpg"]
    assert len(db.scalars(select(Snapshot)).all()) == 3


def test_a_notification_arrives(monkeypatch):
    received = []

    class Phone(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"])).decode()
            received.append((self.headers["Title"], body))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Phone)
    threading.Thread(target=server.handle_request, daemon=True).start()
    monkeypatch.setattr(notify_service.get_settings(), "notify_url", f"http://127.0.0.1:{server.server_port}/topic")

    assert notify_service.notify("Motion", "Something moves at Eingangstür.")
    assert received == [("Motion", "Something moves at Eingangstür.")]
    server.server_close()


@pytest.mark.parametrize("address", ["", "http://127.0.0.1:9/secret-topic", "file:///etc/secret-topic"])
def test_a_failed_notification_is_harmless_and_keeps_the_address_secret(monkeypatch, caplog, address):
    monkeypatch.setattr(notify_service.get_settings(), "notify_url", address)

    assert notify_service.notify("Motion", "text") is False
    assert "secret-topic" not in caplog.text
