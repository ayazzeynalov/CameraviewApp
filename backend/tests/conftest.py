"""Test setup: the real app and real login code on an in-memory SQLite database."""

import os

from cryptography.fernet import Fernet

TEST_USERNAME = "test-admin"
TEST_PASSWORD = "test-password"

# Settings are read when app modules are imported, so these must be set first.
os.environ["SECRET_KEY"] = "test-only-secret-key-that-is-long-enough"
os.environ["ONVIF_CREDENTIAL_KEY"] = Fernet.generate_key().decode()
os.environ["DEFAULT_USERNAME"] = TEST_USERNAME
os.environ["DEFAULT_PASSWORD"] = TEST_PASSWORD

import pytest  # noqa: E402
from argon2 import PasswordHasher  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.core import passwords  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services import source_service  # noqa: E402
from app.services.startup_service import ensure_default_user  # noqa: E402


@pytest.fixture
def session_factory(monkeypatch):
    # The real hashes are slow on purpose, and these tests log in very often.
    fast_hasher = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
    monkeypatch.setattr(passwords, "_hasher", fast_hasher)

    # StaticPool keeps one connection, otherwise each one gets its own empty database.
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False)

    with factory() as db:
        ensure_default_user(db)
        db.commit()

    yield factory
    engine.dispose()


@pytest.fixture
def db(session_factory):
    with session_factory() as session:
        yield session


@pytest.fixture
def client(session_factory):
    def override_get_db():
        with session_factory() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    # Without "with", TestClient skips lifespan: no PostgreSQL and no camera polling.
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def loopback_allowed(monkeypatch):
    """For tests with a simulated camera on 127.0.0.1, which is blocked otherwise."""
    really_blocked = source_service.is_blocked_ip
    monkeypatch.setattr(
        source_service, "is_blocked_ip", lambda ip: ip != "127.0.0.1" and really_blocked(ip)
    )
