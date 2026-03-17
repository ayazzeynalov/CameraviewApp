from app.api.routes.auth import router as auth_router
from app.api.routes.cameras import router as cameras_router
from app.api.routes.events import router as events_router

__all__ = ["auth_router", "cameras_router", "events_router"]
