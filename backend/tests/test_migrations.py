"""Run every migration against a new, empty Postgres database."""

import uuid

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


def test_consent_withdrawn_before_deletion_existed_is_deleted_too(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    withdrawn, active, returned = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    with empty_database() as url:
        monkeypatch.setattr(settings, "database_url", url)
        command.upgrade(alembic_config(), "0005")
        with connect(url) as connection:
            for account in (withdrawn, active, returned):
                connection.execute(
                    "INSERT INTO accounts (id, google_id, email, name, created_at)"
                    " VALUES (%s, %s, 'a@example.com', 'A', now())",
                    (account, str(account)),
                )
            for account, action, day in (
                (withdrawn, "approved", "2026-12-01"),
                (withdrawn, "withdrawn", "2026-12-05"),
                (active, "approved", "2026-12-01"),
                (returned, "withdrawn", "2026-12-05"),
                (returned, "approved", "2026-12-06"),
            ):
                connection.execute(
                    "INSERT INTO consent_events"
                    " (student_id, actor_id, action, notice_version, created_at)"
                    " VALUES (%s, %s, %s, 'draft-1', %s)",
                    (account, uuid.uuid4(), action, f"{day}T00:00:00Z"),
                )

        command.upgrade(alembic_config(), "head")

        with connect(url) as connection:
            waiting = connection.execute(
                "SELECT id, (deletion_requested_at AT TIME ZONE 'UTC')::date::text"
                " FROM accounts WHERE deletion_requested_at IS NOT NULL"
            ).fetchall()
    assert waiting == [(withdrawn, "2026-12-05")]
