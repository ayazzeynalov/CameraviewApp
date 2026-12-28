import os
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.activity_event import ActivityEvent
from app.models.camera import Camera
from app.models.snapshot import Snapshot
from app.services import cleanup_service

NOW = datetime(2026, 6, 1, tzinfo=timezone.utc)


@pytest.fixture
def folder(monkeypatch, tmp_path):
    settings = cleanup_service.get_settings()
    monkeypatch.setattr(settings, "snapshot_dir", str(tmp_path))
    monkeypatch.setattr(settings, "snapshot_retention_days", 30)
    return tmp_path


@pytest.fixture
def db():
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(Camera(id=1, name="Door", room="Hall", rtsp_url="rtsp://10.0.0.5/x"))
        session.commit()
        yield session


def add_file(folder, name, days_old):
    file = folder / name
    file.write_bytes(b"picture")
    changed = (NOW - timedelta(days=days_old)).timestamp()
    os.utime(file, (changed, changed))
    return file


def add_snapshot(db, folder, name, days_old):
    file = add_file(folder, name, days_old)
    db.add(Snapshot(camera_id=1, file_path=str(file), created_at=NOW - timedelta(days=days_old)))
    db.commit()
    return file


def test_only_old_snapshots_are_removed(db, folder):
    old = add_snapshot(db, folder, "camera_1_old.png", 31)
    recent = add_snapshot(db, folder, "camera_1_recent.png", 29)

    assert cleanup_service.remove_old_snapshots(db, now=NOW) == 1
    assert not old.exists() and recent.exists()
    assert db.scalar(select(func.count()).select_from(Snapshot)) == 1


def test_pictures_of_deleted_cameras_go_too(db, folder):
    left_over = add_file(folder, "camera_9_old.png", 31)
    # Written a moment ago: its entry may simply not be saved yet.
    fresh = add_file(folder, "camera_9_new.png", 0)

    cleanup_service.remove_old_snapshots(db, now=NOW)

    assert not left_over.exists() and fresh.exists()


def test_other_files_are_never_touched(db, folder):
    other = add_file(folder, "family-photo.png", 400)
    keep = add_file(folder, ".gitkeep", 400)

    cleanup_service.remove_old_snapshots(db, now=NOW)

    assert other.exists() and keep.exists()


def test_without_a_limit_everything_stays(db, folder, monkeypatch):
    monkeypatch.setattr(cleanup_service.get_settings(), "snapshot_retention_days", 0)
    old = add_snapshot(db, folder, "camera_1_old.png", 4000)

    assert cleanup_service.remove_old_snapshots(db, now=NOW) == 0
    assert old.exists()


def test_old_activity_is_removed_only_with_a_limit(db, monkeypatch):
    for days in (10, 100):
        db.add(ActivityEvent(event_type="t", severity="info", message=str(days), created_at=NOW - timedelta(days=days)))
    db.commit()

    cleanup_service.remove_old_activity(db, now=NOW)
    assert db.scalar(select(func.count()).select_from(ActivityEvent)) == 2

    monkeypatch.setattr(cleanup_service.get_settings(), "activity_retention_days", 90)
    cleanup_service.remove_old_activity(db, now=NOW)
    assert db.scalars(select(ActivityEvent.message)).all() == ["10"]
