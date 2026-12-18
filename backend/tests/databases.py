"""Real, throwaway Postgres databases for tests."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from psycopg import sql
from sqlalchemy import make_url

from app.core.config import settings

BACKEND = Path(__file__).resolve().parent.parent


def alembic_config() -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    return config


def connect(url: str) -> psycopg.Connection:
    plain = make_url(url).set(drivername="postgresql")
    return psycopg.connect(
        plain.render_as_string(hide_password=False), autocommit=True, connect_timeout=5
    )


@contextmanager
def empty_database() -> Iterator[str]:
    """Create an empty database, give its address, and drop it afterwards."""
    name = f"test_{uuid.uuid4().hex}"
    url = make_url(settings.database_url).set(database=name)
    with connect(settings.database_url) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            yield url.render_as_string(hide_password=False)
        finally:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@contextmanager
def migrated_database() -> Iterator[str]:
    with empty_database() as url:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(settings, "database_url", url)
            command.upgrade(alembic_config(), "head")
        yield url
