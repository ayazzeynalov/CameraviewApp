"""Watches cameras for motion as a separate process: python -m app.motion"""

import logging
import signal
import threading

from prometheus_client import start_http_server

from app.core.metrics import WORKER_METRICS_PORT
from app.services.motion_watcher import watch_cameras
from app.services.startup_service import initialize_database

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    stop = threading.Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())

    initialize_database()
    start_http_server(WORKER_METRICS_PORT)
    watch_cameras(stop)
