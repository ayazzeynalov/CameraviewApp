from sqlalchemy.orm import DeclarativeBase


# Models import Base, so this module must not import models. Importing anything from
# app.models registers all of them, see app/models/__init__.py.
class Base(DeclarativeBase):
    pass
