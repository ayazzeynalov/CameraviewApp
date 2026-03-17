from urllib.parse import urlparse


SOURCE_TYPE_RTSP = "rtsp"
SOURCE_TYPE_HLS = "hls"
SOURCE_TYPE_UNKNOWN = "unknown"


def detect_source_type(source_url: str) -> str:
    parsed = urlparse(source_url)
    scheme = (parsed.scheme or "").lower()
    path = (parsed.path or "").lower()

    if scheme == "rtsp":
        return SOURCE_TYPE_RTSP

    if scheme in {"http", "https"} and path.endswith(".m3u8"):
        return SOURCE_TYPE_HLS

    return SOURCE_TYPE_UNKNOWN
