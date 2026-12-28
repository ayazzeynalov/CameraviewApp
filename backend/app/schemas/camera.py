from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class CameraBase(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    room: str = Field(min_length=1, max_length=120)
    rtsp_url: str = Field(min_length=1)
    onvif_host: str | None = None
    onvif_port: int | None = Field(default=None, ge=1, le=65535)
    onvif_username: str | None = None
    is_active: bool = True
    motion_detection: bool = False


class CameraCreate(CameraBase):
    onvif_password: str | None = Field(default=None, max_length=255)


class CameraUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    room: str | None = Field(default=None, min_length=1, max_length=120)
    rtsp_url: str | None = Field(default=None, min_length=1)
    onvif_host: str | None = None
    onvif_port: int | None = Field(default=None, ge=1, le=65535)
    onvif_username: str | None = None
    onvif_password: str | None = Field(default=None, max_length=255)
    is_active: bool | None = None
    motion_detection: bool | None = None


class CameraStatusSummary(BaseModel):
    camera_id: int
    status: str
    last_checked_at: datetime
    details: str | None = None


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
