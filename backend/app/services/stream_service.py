from app.core.config import get_settings
from app.models.camera import Camera
from app.schemas.camera import CameraStreamInfo
from app.services.source_service import (
    SOURCE_TYPE_HLS,
    SOURCE_TYPE_RTSP,
    SOURCE_TYPE_UNKNOWN,
    detect_source_type,
)


def build_stream_info(camera: Camera) -> CameraStreamInfo:
    settings = get_settings()
    source_type = detect_source_type(camera.rtsp_url)

    if source_type == SOURCE_TYPE_HLS:
        stream_path = "direct-hls"
        hls_url = camera.rtsp_url
    elif source_type == SOURCE_TYPE_RTSP:
        stream_path = f"camera-{camera.id}"
        # STUB: This assumes MediaMTX exposes HLS as /hls/camera-{id}/index.m3u8.
        # Real integration can map paths dynamically via MediaMTX API.
        hls_url = f"{settings.media_hls_base_url}/{stream_path}/index.m3u8"
    else:
        stream_path = "unsupported-source"
        hls_url = camera.rtsp_url
        source_type = SOURCE_TYPE_UNKNOWN

    return CameraStreamInfo(
        camera_id=camera.id,
        stream_path=stream_path,
        hls_url=hls_url,
        source_type=source_type,
        webrtc_url=None,
    )
