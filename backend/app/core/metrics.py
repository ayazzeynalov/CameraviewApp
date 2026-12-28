"""Numbers for Prometheus. The API serves them on /metrics, the worker on its own port."""

import time

from fastapi import FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

WORKER_METRICS_PORT = 9100

REQUESTS = Counter(
    "cameraview_http_requests_total",
    "Answered API requests",
    ["method", "route", "status"],
)
REQUEST_DURATION = Histogram(
    "cameraview_http_request_duration_seconds",
    "Time until the API answered",
    ["method", "route"],
    # A snapshot can take up to 15 seconds.
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 15),
)
CAMERA_UP = Gauge(
    "cameraview_camera_up",
    "1 while an active camera can be reached, otherwise 0",
    ["camera_id", "camera"],
)
LAST_CAMERA_CHECK = Gauge(
    "cameraview_last_camera_check_timestamp_seconds",
    "When the background check of all cameras last finished",
)
LAST_BACKUP = Gauge(
    "cameraview_last_backup_timestamp_seconds",
    "When the last database backup was made and tested, 0 if there is none",
)
MOTION_EVENTS = Counter(
    "cameraview_motion_events_total",
    "Recorded movements",
    ["camera"],
)
MOTION_WATCHING = Gauge(
    "cameraview_motion_watching",
    "1 while the motion detector receives pictures of a camera",
    ["camera"],
)


def record_camera_check(states: dict[tuple[int, str], bool]) -> None:
    """Takes (camera id, name) -> reachable for every active camera."""
    # Start from scratch, otherwise deleted cameras would stay offline forever.
    CAMERA_UP.clear()
    for (camera_id, name), reachable in states.items():
        CAMERA_UP.labels(camera_id=str(camera_id), camera=name).set(1 if reachable else 0)
    LAST_CAMERA_CHECK.set_to_current_time()


def install_metrics(app: FastAPI) -> None:
    @app.middleware("http")
    async def measure(request: Request, call_next):
        started = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            # The route pattern, not the address: /cameras/{camera_id} is one series,
            # while /cameras/1, /cameras/2 and so on would be one per camera.
            route = getattr(request.scope.get("route"), "path", "unknown")
            if route not in {"/health", "/metrics"}:
                REQUESTS.labels(request.method, route, str(status)).inc()
                REQUEST_DURATION.labels(request.method, route).observe(time.perf_counter() - started)

    # Not reachable from outside: the proxies pass only /api and /hls to the backend side.
    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
