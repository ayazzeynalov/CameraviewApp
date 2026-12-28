from alembic import context
from sqlalchemy.engine import Connection

import app.models  # noqa: F401  registers all tables
from app.db.base import Base
from app.db.session import engine


def run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


# The application passes its own connection, so that migrations run under its lock.
connection = context.config.attributes.get("connection")
if connection is not None:
    run(connection)
else:
    with engine.connect() as connection:
        run(connection)
