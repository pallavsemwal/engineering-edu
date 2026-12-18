from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.api.signed_in import AccountsDep, SessionToken, SignedIn
from app.core.config import settings
from app.core.rate_limit import limit_per_address
from app.services import accounts as service
from app.services.accounts import AccountBeingDeleted
from app.services.google import GoogleUnavailable, InvalidGoogleToken

router = APIRouter(prefix="/v1/auth", tags=["sign-in"])


class GoogleSignInRequest(BaseModel):
    id_token: str = Field(max_length=4096, description="The credential from Google's button")


class SessionResponse(BaseModel):
    session_token: str = Field(description="Send as 'Authorization: Bearer <session_token>'")
    expires_at: datetime


async def limit_sign_ins(request: Request) -> None:
    await limit_per_address(
        request, action="sign-in", per_minute=settings.sign_in_attempts_per_minute
    )


@router.post("/google", dependencies=[Depends(limit_sign_ins)])
def sign_in_with_google(body: GoogleSignInRequest, accounts: AccountsDep) -> SessionResponse:
    """Sign in with a Google ID token. Creates the account the first time."""
    try:
        session = service.sign_in_with_google(accounts, body.id_token)
    except InvalidGoogleToken as error:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Google sign-in failed. Please try again."
        ) from error
    except GoogleUnavailable as error:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Google sign-in isn't available right now. Please try again later.",
        ) from error
    except AccountBeingDeleted as error:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "This account is being deleted. You can start again once that's done, within 7 days.",
        ) from error
    return SessionResponse(session_token=session.token, expires_at=session.expires_at)


@router.post("/sign-out", status_code=status.HTTP_204_NO_CONTENT)
def sign_out(_: SignedIn, token: SessionToken, accounts: AccountsDep) -> None:
    """End this session. Other devices stay signed in."""
    service.sign_out(accounts, token)
