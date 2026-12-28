from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator

from app.schemas.text import PlainText, TrimmedText
from app.services.source_service import validate_host, validate_source_url


Name = Annotated[TrimmedText, Field(min_length=1, max_length=120)]
SourceUrl = Annotated[str, AfterValidator(validate_source_url)]
OnvifHost = Annotated[
    TrimmedText,
    Field(max_length=255),
    # An empty field in a form means "not set".
    AfterValidator(lambda host: validate_host(host) if host else None),
]
OnvifUsername = Annotated[PlainText, Field(max_length=120)]
OnvifPassword = Annotated[PlainText, Field(max_length=255)]


class CameraBase(BaseModel):
    name: Name
    room: Name
    rtsp_url: SourceUrl
    onvif_host: OnvifHost | None = None
    onvif_port: int | None = Field(default=None, ge=1, le=65535)
    onvif_username: OnvifUsername | None = None
    is_active: bool = True
    motion_detection: bool = False


class CameraCreate(CameraBase):
    onvif_password: OnvifPassword | None = None


class CameraUpdate(BaseModel):
    """Only the fields that are sent are changed."""

    name: Name | None = None
    room: Name | None = None
    rtsp_url: SourceUrl | None = None
    onvif_host: OnvifHost | None = None
    onvif_port: int | None = Field(default=None, ge=1, le=65535)
    onvif_username: OnvifUsername | None = None
    onvif_password: OnvifPassword | None = None
    is_active: bool | None = None
    motion_detection: bool | None = None

    @field_validator("name", "room", "rtsp_url", "is_active", "motion_detection")
    @classmethod
    def refuse_null(cls, value: object) -> object:
        # Leaving a field out is fine, but these columns cannot be empty.
        if value is None:
            raise ValueError("must not be null")
        return value


class CameraStatusSummary(BaseModel):
    camera_id: int
    status: str
    last_checked_at: datetime
    details: str | None = None


class CameraPicture(BaseModel):
    file_url: str
    trigger: str
    created_at: datetime


class CameraRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    room: str
    rtsp_url: str
    onvif_host: str | None
    onvif_port: int | None
    has_onvif_credentials: bool
    source_type: str
    latest_status: CameraStatusSummary | None = None
    latest_snapshot: CameraPicture | None = None
    is_active: bool
    motion_detection: bool
    created_at: datetime


class CameraStreamInfo(BaseModel):
    camera_id: int
    stream_path: str
    hls_url: str
    source_type: str = "rtsp"
    webrtc_url: str | None = None


class CameraPTZResponse(BaseModel):
    camera_id: int
    action: str
    accepted: bool
    message: str
