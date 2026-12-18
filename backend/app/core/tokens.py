import hashlib
import secrets


def new_token() -> str:
    """A secret that can't be guessed. Store only its hash."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> bytes:
    # Plain SHA-256 is enough: the token is long and random, so it can't be guessed.
    return hashlib.sha256(token.encode()).digest()
