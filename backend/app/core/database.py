from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlmodel import Session

CONNECT_TIMEOUT_SECONDS = 2


def get_session(request: Request) -> Iterator[Session]:
    """One database session for each request. Services commit; anything not committed is undone."""
    with Session(request.app.state.engine) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]
