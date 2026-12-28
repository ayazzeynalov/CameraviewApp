from datetime import datetime

from pydantic import BaseModel, ConfigDict


class SnapshotRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    camera_id: int
    file_path: str
    trigger: str
    file_url: str | None = None
    preview_url: str | None = None
    created_at: datetime
