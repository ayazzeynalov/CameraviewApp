from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


# Import models so SQLAlchemy registers them with Base.metadata.
from app.models.activity_event import ActivityEvent  # noqa: E402,F401
from app.models.camera import Camera  # noqa: E402,F401
from app.models.camera_status import CameraStatus  # noqa: E402,F401
from app.models.snapshot import Snapshot  # noqa: E402,F401
from app.models.user import User  # noqa: E402,F401
