import re

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.camera import Camera
from app.services import media_service


class FakeMediaServer:
    """Remembers paths like MediaMTX does, and can be told to be unreachable."""

    def __init__(self):
        self.paths = {}
        self.calls = []
        self.reachable = True

    def __call__(self, method, endpoint, body=None):
        if not self.reachable:
            raise media_service.MediaServerError("media server is not reachable")
        action, _, name = endpoint.partition("/")
        if method != "GET":
            self.calls.append((method, name))
        if action == "add":
            self.paths[name] = {"name": name, **body}
        elif action == "patch":
            self.paths[name].update(body)
        elif action == "delete":
            del self.paths[name]
        # Like the real one, which never shows the login of a source.
        shown = [
            {**path, "source": re.sub(r"//[^/@]+@", "//<redacted>:<redacted>@", path.get("source", ""))}
            for path in self.paths.values()
        ]
        return {"pageCount": 1, "items": shown}


@pytest.fixture
def server(monkeypatch):
    fake = FakeMediaServer()
    monkeypatch.setattr(media_service, "_sent_sources", {})
    monkeypatch.setattr(media_service, "_call_api", fake)
    monkeypatch.setattr(media_service.get_settings(), "media_api_url", "http://media")
    return fake


@pytest.fixture
def db():
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def add_camera(db, **values):
    camera = Camera(**{"name": "Door", "room": "Hall", "rtsp_url": "rtsp://10.0.0.5/live", "is_active": True, **values})
    db.add(camera)
    db.commit()
    return camera


def test_active_cameras_get_a_path_that_connects_on_demand(server, db):
    camera = add_camera(db)
    add_camera(db, is_active=False)
    add_camera(db, rtsp_url="ftp://10.0.0.6/video")

    assert media_service.sync_media_paths(db) == {"added": 1, "updated": 0, "removed": 0}
    assert server.paths == {
        f"hls/camera-{camera.id}": {
            "name": f"hls/camera-{camera.id}",
            "source": "rtsp://10.0.0.5/live",
            "sourceOnDemand": True,
        }
    }


@pytest.mark.parametrize("login", ["", "user:secret@"])
def test_nothing_is_sent_when_nothing_changed(server, db, login):
    add_camera(db, rtsp_url=f"rtsp://{login}10.0.0.5/live")
    media_service.sync_media_paths(db)
    server.calls.clear()

    media_service.sync_media_paths(db)

    # Changing a path would interrupt people who are watching.
    assert server.calls == []


def test_changed_and_deleted_cameras_are_followed(server, db):
    changed = add_camera(db)
    deleted = add_camera(db)
    media_service.sync_media_paths(db)

    changed.rtsp_url = "rtsp://10.0.0.9/live"
    db.delete(deleted)
    db.commit()

    assert media_service.sync_media_paths(db) == {"added": 0, "updated": 1, "removed": 1}
    assert [path["source"] for path in server.paths.values()] == ["rtsp://10.0.0.9/live"]


def test_a_new_camera_password_is_passed_on(server, db):
    camera = add_camera(db, rtsp_url="rtsp://user:old@10.0.0.5/live")
    media_service.sync_media_paths(db)

    camera.rtsp_url = "rtsp://user:new@10.0.0.5/live"
    db.commit()

    assert media_service.sync_media_paths(db)["updated"] == 1
    assert [path["source"] for path in server.paths.values()] == ["rtsp://user:new@10.0.0.5/live"]


def test_paths_return_after_the_media_server_restarted(server, db):
    add_camera(db)
    media_service.sync_media_paths(db)
    server.paths.clear()

    assert media_service.sync_media_paths(db)["added"] == 1


def test_paths_of_others_are_left_alone(server, db):
    server.paths["something-else"] = {"name": "something-else"}

    media_service.sync_media_paths(db)

    assert "something-else" in server.paths


def test_unreachable_media_server_does_not_break_the_request(server, db, caplog):
    add_camera(db, rtsp_url="rtsp://user:camera-password@10.0.0.5/live")
    server.reachable = False

    media_service.try_sync_media_paths(db)

    assert "will retry" in caplog.text
    assert "camera-password" not in caplog.text
