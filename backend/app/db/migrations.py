from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect
from sqlalchemy.engine import Connection

CONFIG_FILE = Path(__file__).resolve().parents[2] / "alembic.ini"

# What the tables looked like before there were migrations.
FIRST_REVISION = "0001"


def migrate(connection: Connection) -> None:
    """Bring the tables up to date, whatever state they are in."""
    config = Config(str(CONFIG_FILE))
    config.attributes["connection"] = connection

    tables = inspect(connection).get_table_names()
    if "users" in tables and "alembic_version" not in tables:
        # Made by an older version that created the tables directly.
        command.stamp(config, FIRST_REVISION)
    command.upgrade(config, "head")
