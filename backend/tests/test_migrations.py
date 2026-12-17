"""Run every migration against a new, empty Postgres database."""

import pytest
from alembic import command

from app.core.config import settings
from tests.databases import alembic_config, connect, empty_database


def test_migrations_enable_vector_search_on_an_empty_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with empty_database() as url:
        monkeypatch.setattr(settings, "database_url", url)

        command.upgrade(alembic_config(), "head")

        with connect(url) as connection:
            extensions = connection.execute("SELECT extname FROM pg_extension").fetchall()
        assert ("vector",) in extensions


def test_models_match_the_migrated_database(monkeypatch: pytest.MonkeyPatch) -> None:
    with empty_database() as url:
        monkeypatch.setattr(settings, "database_url", url)
        command.upgrade(alembic_config(), "head")

        command.check(alembic_config())  # raises if a model has no matching migration


def test_every_migration_can_be_undone(monkeypatch: pytest.MonkeyPatch) -> None:
    with empty_database() as url:
        monkeypatch.setattr(settings, "database_url", url)
        command.upgrade(alembic_config(), "head")

        command.downgrade(alembic_config(), "base")
        command.upgrade(alembic_config(), "head")
