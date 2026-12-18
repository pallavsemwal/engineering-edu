"""Decides whether someone may approve for a student. Replace this to add a stronger ID check."""

from app.models.accounts import Account
from app.services.accounts import is_adult


def may_approve(guardian: Account, student: Account) -> bool:
    """The person has the emailed link, is a different person and says they are an adult."""
    return guardian.id != student.id and is_adult(guardian)
