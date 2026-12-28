import logging
import time
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import get_password_hash
from app.db.migrations import migrate
from app.db.session import engine
from app.models.user import User
from app.services.activity_service import log_event
from app.services.status_service import ensure_status_rows_for_all_cameras

# Any number works, as long as every process uses the same one.
STARTUP_LOCK_ID = 20261227

DATABASE_ATTEMPTS = 20
DATABASE_WAIT_SECONDS = 1.5

logger = logging.getLogger(__name__)


def ensure_snapshot_directory() -> None:
    settings = get_settings()
    Path(settings.snapshot_dir).mkdir(parents=True, exist_ok=True)


def ensure_default_user(db: Session) -> None:
    settings = get_settings()
    existing_user = db.scalar(select(User).where(User.username == settings.default_username))
    if existing_user:
        return

    user = User(
        username=settings.default_username,
        password_hash=get_password_hash(settings.default_password),
    )
    db.add(user)
    log_event(
        db,
        event_type="auth.default_user_seeded",
        message=f"Default user '{settings.default_username}' created",
    )


def run_startup_tasks(db: Session) -> None:
    ensure_snapshot_directory()
    ensure_default_user(db)
    ensure_status_rows_for_all_cameras(db)


def wait_for_database() -> None:
    """Give the database a moment. It may start at the same time as this process."""
    for attempt in range(1, DATABASE_ATTEMPTS + 1):
        try:
            with engine.connect():
                return
        except OperationalError:
            if attempt == DATABASE_ATTEMPTS:
                raise
            logger.info("Waiting for the database (%s/%s)", attempt, DATABASE_ATTEMPTS)
            time.sleep(DATABASE_WAIT_SECONDS)


def initialize_database() -> None:
    """Create or update the tables and the default user. Safe to run in several processes at once."""
    wait_for_database()
    with engine.begin() as connection:
        # Held until the transaction ends. Without it, processes that start together
        # on an empty database would all try to create the same tables and user.
        if connection.dialect.name == "postgresql":
            connection.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": STARTUP_LOCK_ID})

        migrate(connection)
        with Session(bind=connection) as db:
            run_startup_tasks(db)
            db.commit()
