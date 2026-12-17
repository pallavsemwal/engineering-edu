"""The shared check for personal student endpoints.

Put them under /v1/student/ and take `student: ActiveStudent`. It refuses anyone whose consent
isn't active right now. A test finds every endpoint and fails if one has no check.
"""

from typing import Annotated

from fastapi import Depends, HTTPException, status

from app.api.consent_access import ConsentDep
from app.api.signed_in import SignedIn
from app.models.accounts import Account
from app.services.consent import next_step


def get_active_student(account: SignedIn, consent: ConsentDep) -> Account:
    if next_step(consent, account) is not None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Your account isn't ready yet. See next_step in /v1/me."
        )
    return account


ActiveStudent = Annotated[Account, Depends(get_active_student)]
