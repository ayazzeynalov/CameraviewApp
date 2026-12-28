"""The work that happens without a request. It must run in one process only."""

import asyncio

from app.services.cleanup_service import cleanup_loop
from app.services.status_service import poll_camera_status_loop


async def run_background_jobs() -> None:
    await asyncio.gather(poll_camera_status_loop(), cleanup_loop())
