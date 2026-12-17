"""Check that a Google ID token is genuine and meant for us.

Rules: https://developers.google.com/identity/gsi/web/guides/verify-google-id-token
"""

from dataclasses import dataclass
from functools import lru_cache

import jwt
from jwt import PyJWKClient
from jwt.exceptions import PyJWKClientConnectionError, PyJWTError

from app.core.config import settings

ISSUERS = ("https://accounts.google.com", "accounts.google.com")
CLOCK_DIFFERENCE_SECONDS = 10


class InvalidGoogleToken(Exception):
    """The token is expired, altered, or not for this app."""


class GoogleUnavailable(Exception):
    """Sign-in isn't set up, or Google's public keys can't be fetched."""


@dataclass(frozen=True)
class GooglePerson:
    google_id: str
    email: str
    name: str


def verify_google_token(token: str) -> GooglePerson:
    if not settings.google_client_id:
        raise GoogleUnavailable
    try:
        key = _google_keys(settings.google_keys_url).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            audience=settings.google_client_id,
            issuer=ISSUERS,
            leeway=CLOCK_DIFFERENCE_SECONDS,
            options={"require": ["exp", "iat", "aud", "iss", "sub", "email"]},
        )
    except PyJWKClientConnectionError as error:
        raise GoogleUnavailable from error
    except PyJWTError as error:
        raise InvalidGoogleToken from error
    if claims.get("email_verified") is not True:
        raise InvalidGoogleToken
    return GooglePerson(
        google_id=claims["sub"], email=claims["email"], name=claims.get("name") or ""
    )


@lru_cache(maxsize=4)
def _google_keys(url: str) -> PyJWKClient:
    """Fetches Google's public keys and remembers them, so most sign-ins need no extra request."""
    return PyJWKClient(url, timeout=5)
