"""Check how many SQL queries a block of code runs, to catch N+1 problems."""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, event


@contextmanager
def expect_queries(expected: int) -> Iterator[None]:
    """Fail unless exactly `expected` queries run inside the block, on any engine."""
    queries: list[str] = []

    def record(_conn: object, _cursor: object, statement: str, *_: object) -> None:
        queries.append(statement)

    event.listen(Engine, "before_cursor_execute", record)
    try:
        yield
    finally:
        event.remove(Engine, "before_cursor_execute", record)

    if len(queries) != expected:
        listing = "\n".join(queries)
        raise AssertionError(f"expected {expected} queries but ran {len(queries)}:\n{listing}")
