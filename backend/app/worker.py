"""Camera checks and cleanup as a separate process: python -m app.worker"""

import asyncio
import logging
import signal
from contextlib import suppress

from prometheus_client import start_http_server

from app.core.metrics import WORKER_METRICS_PORT
from app.services.background import run_background_jobs
from app.services.startup_service import initialize_database

logger = logging.getLogger(__name__)


async def run() -> None:
    jobs = asyncio.create_task(run_background_jobs())

    # As PID 1 in a container, Python ignores SIGTERM unless it is handled, and
    # Kubernetes would kill the pod only after the full grace period.
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(signum, jobs.cancel)

    logger.info("Background jobs started")
    with suppress(asyncio.CancelledError):
        await jobs
    logger.info("Background jobs stopped")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    initialize_database()
    start_http_server(WORKER_METRICS_PORT)
    asyncio.run(run())
