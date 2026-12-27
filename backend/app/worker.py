"""Camera status polling as a separate process: python -m app.worker"""

import asyncio
import logging
import signal
from contextlib import suppress

from prometheus_client import start_http_server

from app.core.metrics import WORKER_METRICS_PORT
from app.services.startup_service import initialize_database
from app.services.status_service import poll_camera_status_loop

logger = logging.getLogger(__name__)


async def run() -> None:
    poll_task = asyncio.create_task(poll_camera_status_loop())

    # As PID 1 in a container, Python ignores SIGTERM unless it is handled, and
    # Kubernetes would kill the pod only after the full grace period.
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(signum, poll_task.cancel)

    logger.info("Camera status polling started")
    with suppress(asyncio.CancelledError):
        await poll_task
    logger.info("Camera status polling stopped")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    initialize_database()
    start_http_server(WORKER_METRICS_PORT)
    asyncio.run(run())
