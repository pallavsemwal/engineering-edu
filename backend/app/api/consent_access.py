from typing import Annotated

from fastapi import Depends

from app.core.database import SessionDep
from app.repositories.consent import ConsentRepository


def get_consent(session: SessionDep) -> ConsentRepository:
    return ConsentRepository(session)


ConsentDep = Annotated[ConsentRepository, Depends(get_consent)]
