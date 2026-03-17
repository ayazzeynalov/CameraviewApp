from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.schemas.activity import ActivityEventRead
from app.services.activity_service import list_recent_events

router = APIRouter(
    prefix="/events",
    tags=["events"],
    dependencies=[Depends(get_current_user)],
)


@router.get("/recent", response_model=list[ActivityEventRead])
def get_recent_events(
    limit: int = Query(default=20, ge=1, le=200),
    camera_id: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
) -> list[ActivityEventRead]:
    events = list_recent_events(db=db, limit=limit, camera_id=camera_id)
    return events
