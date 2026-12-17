"""Run every migration against a new, empty Postgres database."""

import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from psycopg import sql
from sqlalchemy import make_url

from app.core.config import settings

BACKEND = Path(__file__).resolve().parent.parent


def _connect(url: str) -> psycopg.Connection:
    plain = make_url(url).set(drivername="postgresql")
    return psycopg.connect(
        plain.render_as_string(hide_password=False), autocommit=True, connect_timeout=5
    )


@pytest.fixture
def empty_database(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Create an empty database, point the app's settings at it, and drop it afterwards."""
    admin_url = settings.database_url
    name = f"test_{uuid.uuid4().hex}"
    url = make_url(admin_url).set(database=name).render_as_string(hide_password=False)
    with _connect(admin_url) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        monkeypatch.setattr(settings, "database_url", url)
        try:
            yield url
        finally:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def alembic_config() -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    return config


def test_migrations_enable_vector_search_on_an_empty_database(
    empty_database: str, alembic_config: Config
) -> None:
    command.upgrade(alembic_config, "head")

    with _connect(empty_database) as connection:
        extensions = connection.execute("SELECT extname FROM pg_extension").fetchall()
    assert ("vector",) in extensions


def test_models_match_the_migrated_database(empty_database: str, alembic_config: Config) -> None:
    command.upgrade(alembic_config, "head")

    command.check(alembic_config)  # raises if a model has no matching migration
