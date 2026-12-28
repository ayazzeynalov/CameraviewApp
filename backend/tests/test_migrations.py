import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.migrations import CONFIG_FILE, FIRST_REVISION, migrate


@pytest.fixture
def connection():
    engine = create_engine("sqlite://", poolclass=StaticPool)
    with engine.begin() as connection:
        yield connection


def test_migrations_create_what_the_models_describe(connection):
    migrate(connection)

    # Fails when a model was changed and the migration was forgotten.
    assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []


def test_a_database_from_before_the_migrations_keeps_its_data(connection):
    # The tables as they were then, without the table that Alembic keeps.
    config = Config(str(CONFIG_FILE))
    config.attributes["connection"] = connection
    command.upgrade(config, FIRST_REVISION)
    connection.execute(text("DROP TABLE alembic_version"))
    connection.execute(
        text(
            "INSERT INTO users (username, password_hash, created_at) "
            "VALUES ('somebody', 'hash', '2026-01-01 00:00:00')"
        )
    )

    migrate(connection)
    migrate(connection)

    assert connection.scalar(text("SELECT username FROM users")) == "somebody"
    assert "alembic_version" in inspect(connection).get_table_names()
