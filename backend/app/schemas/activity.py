from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ActivityEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    camera_id: int | None
    camera_name: str | None = None
    user_id: int | None
    event_type: str
    severity: str
    message: str
    details: str | None = None
    created_at: datetime
