import logging

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.activity_event import ActivityEvent

logger = logging.getLogger(__name__)


def log_event(
    db: Session,
    *,
    event_type: str,
    message: str,
    severity: str = "info",
    details: str | None = None,
    camera_id: int | None = None,
    user_id: int | None = None,
) -> None:
    """Best-effort activity logger that should never break app flows."""
    try:
        db.add(
            ActivityEvent(
                event_type=event_type,
                severity=severity,
                message=message[:255],
                details=details,
                camera_id=camera_id,
                user_id=user_id,
            )
        )
    except Exception:
        logger.exception("Failed to queue activity event: %s", event_type)


def list_recent_events(
    db: Session,
    *,
    limit: int = 25,
    camera_id: int | None = None,
) -> list[ActivityEvent]:
    query = (
        select(ActivityEvent)
        .options(selectinload(ActivityEvent.camera))
        .order_by(ActivityEvent.created_at.desc())
        .limit(limit)
    )
    if camera_id is not None:
        query = query.where(ActivityEvent.camera_id == camera_id)

    return db.scalars(query).all()
