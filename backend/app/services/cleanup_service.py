"""Removes old snapshots and activity entries, so that they do not fill the disk."""

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.activity_event import ActivityEvent
from app.models.camera import Camera
from app.models.snapshot import Snapshot
from app.services.activity_service import log_event

logger = logging.getLogger(__name__)

CLEANUP_INTERVAL_SECONDS = 60 * 60


def remove_old_snapshots(db: Session, *, now: datetime | None = None) -> int:
    """Delete snapshots older than SNAPSHOT_RETENTION_DAYS. Returns the number of files."""
    settings = get_settings()
    if settings.snapshot_retention_days <= 0:
        return 0

    limit = (now or datetime.now(timezone.utc)) - timedelta(days=settings.snapshot_retention_days)
    db.execute(delete(Snapshot).where(Snapshot.created_at < limit))
    # Files last: a file without an entry is found again next time, an entry without
    # a file would be a broken picture in the dashboard.
    db.commit()

    known = {Path(path).name for path in db.scalars(select(Snapshot.file_path))}
    removed = 0
    for file in Path(settings.snapshot_dir).glob("camera_*"):
        # Also covers pictures of deleted cameras, which have no entry any more.
        if file.name not in known and file.stat().st_mtime < limit.timestamp():
            file.unlink(missing_ok=True)
            removed += 1

    if removed:
        log_event(
            db,
            event_type="snapshots.cleaned_up",
            message=f"Removed {removed} snapshots older than {settings.snapshot_retention_days} days",
        )
        db.commit()
    return removed


def limit_motion_snapshots(db: Session) -> None:
    """Keep only the newest automatic pictures of each camera."""
    limit = get_settings().motion_snapshot_limit
    for camera_id in db.scalars(select(Camera.id)).all():
        surplus = db.scalars(
            select(Snapshot)
            .where(Snapshot.camera_id == camera_id, Snapshot.trigger == "motion")
            .order_by(Snapshot.created_at.desc())
            .offset(limit)
        ).all()
        files = [Path(snapshot.file_path) for snapshot in surplus]
        for snapshot in surplus:
            db.delete(snapshot)
        db.commit()
        for file in files:
            file.unlink(missing_ok=True)


def remove_old_activity(db: Session, *, now: datetime | None = None) -> None:
    days = get_settings().activity_retention_days
    if days > 0:
        limit = (now or datetime.now(timezone.utc)) - timedelta(days=days)
        db.execute(delete(ActivityEvent).where(ActivityEvent.created_at < limit))
        db.commit()


def _cleanup_once() -> None:
    with SessionLocal() as db:
        remove_old_snapshots(db)
        limit_motion_snapshots(db)
        remove_old_activity(db)


async def cleanup_loop() -> None:
    while True:
        try:
            await asyncio.to_thread(_cleanup_once)
        except Exception:
            # The next round may work again, for example when the database is back.
            logger.exception("Snapshot cleanup failed")
        await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)
