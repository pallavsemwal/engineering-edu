"""The query-count helper guards list endpoints against N+1 queries, so it must count correctly."""

from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, create_engine, text

from app.core.config import settings
from tests.query_count import expect_queries


@pytest.fixture
def connection() -> Iterator[Connection]:
    engine = create_engine(settings.database_url)
    with engine.connect() as connection:
        yield connection
    engine.dispose()


def test_passes_when_the_number_of_queries_is_right(connection: Connection) -> None:
    with expect_queries(2):
        connection.execute(text("SELECT 1"))
        connection.execute(text("SELECT 2"))


def test_fails_and_shows_the_queries_when_there_are_too_many(connection: Connection) -> None:
    message = r"(?s)expected 1.*ran 2.*SELECT 1.*SELECT 2"
    with pytest.raises(AssertionError, match=message), expect_queries(1):
        connection.execute(text("SELECT 1"))
        connection.execute(text("SELECT 2"))


def test_fails_when_there_are_too_few(connection: Connection) -> None:
    with pytest.raises(AssertionError, match=r"expected 1.*ran 0"), expect_queries(1):
        pass


def test_ignores_queries_outside_the_block(connection: Connection) -> None:
    connection.execute(text("SELECT 1"))
    with expect_queries(1):
        connection.execute(text("SELECT 2"))
    connection.execute(text("SELECT 3"))
