import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import get_settings
from app.core.http import SecurityHeadersMiddleware, validation_error_handler
from app.core.metrics import install_metrics
from app.services.background import run_background_jobs
from app.services.startup_service import initialize_database

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()

    if not settings.camera_status_polling_enabled:
        yield
        return

    background_task = asyncio.create_task(run_background_jobs())

    try:
        yield
    finally:
        background_task.cancel()
        with suppress(asyncio.CancelledError):
            await background_task


# The interactive documentation lists every route and loads scripts from a CDN, so it is
# only there for development.
is_development = settings.environment.lower() == "development"

app = FastAPI(
    title=settings.app_name,
    lifespan=lifespan,
    docs_url="/docs" if is_development else None,
    redoc_url="/redoc" if is_development else None,
    openapi_url="/openapi.json" if is_development else None,
)
app.add_exception_handler(RequestValidationError, validation_error_handler)

# Only needed when the frontend runs on another origin, as in development.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    # With "*" and cookies, every website could read the answers.
    allow_credentials="*" not in settings.cors_origins,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
# Added last, so it is the outermost and also covers the answers of the others.
app.add_middleware(
    SecurityHeadersMiddleware, exempt_paths={"/docs", "/redoc"} if is_development else set()
)

install_metrics(app)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(api_router, prefix=settings.api_v1_prefix)
