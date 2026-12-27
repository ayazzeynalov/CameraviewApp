import asyncio

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import app.main as main
from app.models.user import User
from app.services import startup_service


def test_initialize_database_can_run_repeatedly(monkeypatch, tmp_path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    monkeypatch.setattr(startup_service, "engine", engine)
    monkeypatch.setattr(startup_service.get_settings(), "snapshot_dir", str(tmp_path / "snapshots"))

    startup_service.initialize_database()
    startup_service.initialize_database()

    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(User)) == 1


@pytest.mark.parametrize("enabled", [True, False])
def test_api_polls_cameras_only_when_enabled(monkeypatch, enabled):
    started = []

    async def fake_poll_loop():
        started.append(True)
        await asyncio.Event().wait()

    monkeypatch.setattr(main, "initialize_database", lambda: None)
    monkeypatch.setattr(main, "poll_camera_status_loop", fake_poll_loop)
    monkeypatch.setattr(main.settings, "camera_status_polling_enabled", enabled)

    with TestClient(main.app) as client:
        assert client.get("/health").status_code == 200

    assert bool(started) is enabled
