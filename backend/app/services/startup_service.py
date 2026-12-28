import logging
import time
from pathlib import Path

from sqlalchemy import Text, select, text, type_coerce, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.passwords import get_password_hash
from app.db.migrations import migrate
from app.db.session import engine
from app.db.types import ENCRYPTED_PREFIX
from app.models.camera import Camera
from app.models.user import User
from app.services.activity_service import log_event
from app.services.status_service import ensure_status_rows_for_all_cameras

logger = logging.getLogger(__name__)

# Any number works, as long as every process uses the same one.
STARTUP_LOCK_ID = 20261227

DATABASE_ATTEMPTS = 20
DATABASE_WAIT_SECONDS = 1.5


def warn_about_example_values() -> None:
    """Not an error, because an existing installation should still start after an update."""
    settings = get_settings()
    if len(settings.secret_key) < 32 or settings.secret_key.startswith("replace-with"):
        logger.warning("SECRET_KEY is an example or shorter than 32 characters. Please replace it.")
    if settings.default_password == Settings.model_fields["default_password"].default:
        logger.warning("DEFAULT_PASSWORD is the public example. Please choose another one.")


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


def encrypt_camera_addresses(db: Session) -> None:
    """Encrypts addresses that an older version stored as plain text."""
    stored = type_coerce(Camera.rtsp_url, Text)
    rows = db.execute(
        select(Camera.id, stored).where(~stored.startswith(ENCRYPTED_PREFIX, autoescape=True))
    ).all()
    for camera_id, address in rows:
        db.execute(update(Camera).where(Camera.id == camera_id).values(rtsp_url=address))
    if rows:
        logger.info("Encrypted the addresses of %d cameras", len(rows))


def run_startup_tasks(db: Session) -> None:
    warn_about_example_values()
    ensure_snapshot_directory()
    ensure_default_user(db)
    encrypt_camera_addresses(db)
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
