"""Who is making this request. Use SignedIn on every endpoint that touches personal data."""

from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.database import SessionDep
from app.models.accounts import Account
from app.repositories.accounts import AccountRepository
from app.services.accounts import find_signed_in_account

bearer = HTTPBearer(auto_error=False, description="The session_token from signing in")


def get_accounts(session: SessionDep) -> AccountRepository:
    return AccountRepository(session)


AccountsDep = Annotated[AccountRepository, Depends(get_accounts)]


def get_session_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
    if credentials is None:
        raise _not_signed_in()
    return credentials.credentials


SessionToken = Annotated[str, Depends(get_session_token)]


def get_signed_in_account(accounts: AccountsDep, token: SessionToken) -> Account:
    account = find_signed_in_account(accounts, token)
    if account is None:
        raise _not_signed_in()
    return account


SignedIn = Annotated[Account, Depends(get_signed_in_account)]


def _not_signed_in() -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED, "Please sign in.", headers={"WWW-Authenticate": "Bearer"}
    )
