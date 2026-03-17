from datetime import datetime

from pydantic import BaseModel, ConfigDict


class CameraStatusRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    camera_id: int
    status: str
    last_checked_at: datetime
    details: str | None = None
