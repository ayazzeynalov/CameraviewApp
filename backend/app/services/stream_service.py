from app.core.config import get_settings
from app.models.camera import Camera
from app.schemas.camera import CameraStreamInfo
from app.services.source_service import SOURCE_TYPE_UNKNOWN, detect_source_type


def build_stream_info(camera: Camera) -> CameraStreamInfo:
    source_type = detect_source_type(camera.rtsp_url)

    if source_type == SOURCE_TYPE_UNKNOWN:
        return CameraStreamInfo(
            camera_id=camera.id,
            stream_path="unsupported-source",
            hls_url="",
            source_type=source_type,
        )

    # Every supported source goes through the media server. The browser never learns
    # the camera address, which can contain a password.
    stream_path = f"camera-{camera.id}"
    return CameraStreamInfo(
        camera_id=camera.id,
        stream_path=stream_path,
        hls_url=f"{get_settings().media_hls_base_url}/{stream_path}/index.m3u8",
        source_type=source_type,
    )
