import hashlib
from typing import Annotated, Any

from anyio import from_thread
from fastapi import APIRouter, HTTPException, Request, status
from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from app.api.consent_access import ConsentDep
from app.api.signed_in import SignedIn
from app.core.config import settings
from app.core.queue import QueueDep
from app.core.rate_limit import DAY, seconds_to_wait
from app.services import consent as service
from app.services import consent_notice

router = APIRouter(prefix="/v1/consent", tags=["consent"])

# The same rule browsers use for email fields. It also refuses lists of addresses and line breaks.
EMAIL = r"^[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-zA-Z0-9-]+(\.[a-zA-Z0-9-]+)+$"
Email = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=254, pattern=EMAIL),
    AfterValidator(str.lower),
]


class Notice(BaseModel):
    version: str = consent_notice.VERSION
    text: str = consent_notice.TEXT


class ConsentResponse(BaseModel):
    status: service.Status
    notice: Notice = Notice()


class AgreeRequest(BaseModel):
    notice_version: str = Field(max_length=50, description="The version that was shown")


class GuardianRequest(BaseModel):
    guardian_email: Email


class LinkRequest(BaseModel):
    token: str = Field(max_length=100, description="The part of the link after #")


class ApproveRequest(LinkRequest, AgreeRequest):
    pass


class OpenedRequest(BaseModel):
    student_name: str
    notice: Notice = Notice()


@router.get("")
def read_consent(account: SignedIn, consent: ConsentDep) -> ConsentResponse:
    """Where your consent stands, and what you would be agreeing to."""
    return ConsentResponse(status=service.status(consent, account))


@router.post("", status_code=status.HTTP_204_NO_CONTENT)
def agree(body: AgreeRequest, account: SignedIn, consent: ConsentDep) -> None:
    """Agree for yourself. Only for students who are 18 or over."""
    try:
        service.agree_for_self(consent, account, notice_version=body.notice_version)
    except service.NotAllowed as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    except service.NoticeChanged as error:
        raise _notice_changed() from error


@router.post("/requests", status_code=status.HTTP_202_ACCEPTED)
def ask_guardian(
    body: GuardianRequest,
    account: SignedIn,
    consent: ConsentDep,
    queue: QueueDep,
    request: Request,
) -> None:
    """Email a Guardian to ask for approval. Replaces any earlier request."""

    def may_email(address: str) -> bool:
        return from_thread.run(_count_email, request.app.state.redis, address)

    try:
        request_id = service.ask_guardian(
            consent, account, body.guardian_email, may_email=may_email
        )
    except service.NotAllowed as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    except service.TooManyRequests as error:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests today. Please try tomorrow."
        ) from error
    queue.add("send_guardian_request", str(request_id))


@router.post("/requests/open")
def open_request(body: LinkRequest, consent: ConsentDep) -> OpenedRequest:
    """What the Guardian sees first. Needs no sign-in and doesn't use up the link."""
    try:
        return OpenedRequest(student_name=service.open_request(consent, body.token))
    except service.LinkNotValid as error:
        raise _link_not_valid() from error


@router.post("/requests/approve", status_code=status.HTTP_204_NO_CONTENT)
def approve(body: ApproveRequest, guardian: SignedIn, consent: ConsentDep) -> None:
    """Approve as the Guardian. The link can't be used again."""
    try:
        service.approve(consent, guardian, body.token, notice_version=body.notice_version)
    except service.LinkNotValid as error:
        raise _link_not_valid() from error
    except service.NoticeChanged as error:
        raise _notice_changed() from error
    except service.GuardianNotAccepted as error:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "A Guardian must be 18 or over, give their date of birth and use their own account.",
        ) from error


async def _count_email(redis: Any, address: str) -> bool:
    # Hashed, so the limit doesn't keep a list of addresses.
    key = f"guardian-email:{hashlib.sha256(address.encode()).hexdigest()}"
    return not await seconds_to_wait(redis, key, limit=settings.guardian_emails_per_day, window=DAY)


def _link_not_valid() -> HTTPException:
    return HTTPException(
        status.HTTP_404_NOT_FOUND,
        "This link no longer works. Ask the student to send a new one.",
    )


def _notice_changed() -> HTTPException:
    return HTTPException(
        status.HTTP_409_CONFLICT, "The consent notice has changed. Please read it again."
    )
