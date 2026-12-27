import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import get_settings
from app.core.metrics import install_metrics
from app.services.startup_service import initialize_database
from app.services.status_service import poll_camera_status_loop

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()

    if not settings.camera_status_polling_enabled:
        yield
        return

    status_poll_task = asyncio.create_task(poll_camera_status_loop())

    try:
        yield
    finally:
        status_poll_task.cancel()
        with suppress(asyncio.CancelledError):
            await status_poll_task


app = FastAPI(title=settings.app_name, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

install_metrics(app)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(api_router, prefix=settings.api_v1_prefix)
