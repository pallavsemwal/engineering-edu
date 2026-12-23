import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated, Any, Literal, Self

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints

from app.api.catalogue import CATALOGUE
from app.api.signed_in import SignedIn
from app.api.staff_access import needs_role
from app.core.cache import CacheDep
from app.core.database import SessionDep
from app.core.storage import links_to
from app.models.content import ContentKind, ContentStatus
from app.models.staff import Role
from app.repositories.reviews import Found, ReviewRepository
from app.services.content import reviews as service

writers = APIRouter(
    prefix="/v1/staff/content",
    tags=["content"],
    dependencies=[needs_role(Role.AUTHOR, Role.APPROVER)],
)
approvers = APIRouter(
    prefix="/v1/staff", tags=["content"], dependencies=[needs_role(Role.APPROVER)]
)


def get_reviews(session: SessionDep) -> ReviewRepository:
    return ReviewRepository(session)


ReviewsDep = Annotated[ReviewRepository, Depends(get_reviews)]


class VersionSummary(BaseModel):
    id: uuid.UUID
    code: str
    concept: str
    content_set: str
    version: int
    status: ContentStatus
    updated_at: datetime

    @classmethod
    def fields(cls, found: Found) -> dict[str, Any]:
        version = found.version
        return {
            "id": version.id,
            "code": found.code,
            "concept": found.concept_code,
            "content_set": found.set_name,
            "version": version.version,
            "status": version.status,
            "updated_at": version.updated_at,
        }


class VersionPage(BaseModel):
    items: list[VersionSummary]
    next: uuid.UUID | None = Field(description="Send as 'after' to get the next page")


class ReviewResponse(BaseModel):
    decision: Literal["approved", "rejected"]
    reviewed_by: uuid.UUID
    note: str
    created_at: datetime


class VersionResponse(VersionSummary):
    contributors: list[uuid.UUID] = Field(
        description="Who wrote or changed this version. They can't approve it"
    )
    content: dict[str, Any] = Field(description="In the format of the content format guide")
    image_links: dict[str, str] = Field(
        description="Where to load each image in the content, by file name. Links stop working"
        " after a few minutes. One that starts with / is on this API's own address"
    )
    reviews: list[ReviewResponse]

    @classmethod
    def of(cls, reviews: ReviewRepository, kind: ContentKind, found: Found) -> Self:
        return cls(
            **cls.fields(found),
            contributors=found.version.contributors,
            content=found.version.content,
            image_links=links_to(getattr(found.version, "images", {})),
            reviews=[
                ReviewResponse.model_validate(review, from_attributes=True)
                for review in reviews.list_reviews(kind, found.version.id)
            ],
        )


class SeenRequest(BaseModel):
    updated_at: AwareDatetime = Field(
        description="The updated_at of what you were looking at. Refused if it changed since"
    )


class RejectRequest(SeenRequest):
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class EditRequest(SeenRequest):
    content: dict[str, Any] = Field(description="All of the content, not only what changed")


class SwitchRequest(BaseModel):
    content_set: str = Field(max_length=50)


class AvailableSet(BaseModel):
    content_set: str
    approved_problems: int


class LiveSetChangeResponse(BaseModel):
    from_set: str | None
    to_set: str
    changed_by: uuid.UUID
    created_at: datetime


class LiveSetResponse(BaseModel):
    live: str | None
    sets: list[AvailableSet] = Field(description="The sets you can switch to")
    changes: list[LiveSetChangeResponse] = Field(description="The last 50, newest first")


@contextmanager
def _explained() -> Iterator[None]:
    """Turn what the service refuses into the matching response."""
    try:
        yield
    except service.NotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Content not found.") from error
    except service.OwnWork as error:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "You worked on this, so someone else must approve it."
        ) from error
    except service.NotPossible as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    except service.NotValid as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error


@writers.get("/{kind}")
def list_versions(
    kind: ContentKind,
    reviews: ReviewsDep,
    status: ContentStatus = ContentStatus.DRAFT,
    content_set: Annotated[str | None, Query(max_length=50)] = None,
    concept: Annotated[str | None, Query(max_length=200)] = None,
    after: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> VersionPage:
    """The review queue: drafts, unless you ask for another status."""
    found = reviews.list_versions(
        kind,
        status=status,
        content_set=content_set,
        concept=concept,
        after=after,
        limit=limit + 1,
    )
    page = [VersionSummary(**VersionSummary.fields(each)) for each in found[:limit]]
    return VersionPage(items=page, next=page[-1].id if len(found) > limit else None)


@writers.get("/{kind}/{version_id}")
def read_version(kind: ContentKind, version_id: uuid.UUID, reviews: ReviewsDep) -> VersionResponse:
    """One version in full, with its answer, solution, Hints and Likely Mistakes."""
    with _explained():
        return VersionResponse.of(reviews, kind, service.get_version(reviews, kind, version_id))


@writers.put("/{kind}/{version_id}")
def edit(
    kind: ContentKind,
    version_id: uuid.UUID,
    body: EditRequest,
    editor: SignedIn,
    reviews: ReviewsDep,
) -> VersionResponse:
    """Change a draft. Editing something approved or rejected creates a new draft version instead,
    and an approved one stays live until the new one is approved."""
    with _explained():
        found = service.edit(
            reviews, kind, version_id, body.content, seen=body.updated_at, editor=editor.id
        )
        return VersionResponse.of(reviews, kind, found)


@approvers.post("/content/{kind}/{version_id}/approve", status_code=status.HTTP_204_NO_CONTENT)
def approve(
    kind: ContentKind,
    version_id: uuid.UUID,
    body: SeenRequest,
    approver: SignedIn,
    reviews: ReviewsDep,
    cache: CacheDep,
) -> None:
    """Students can see it from now on, if its Content Set is live. The first approved set is."""
    with _explained():
        service.approve(reviews, kind, version_id, seen=body.updated_at, approver=approver.id)
    cache.forget(CATALOGUE)


@approvers.post("/content/{kind}/{version_id}/reject", status_code=status.HTTP_204_NO_CONTENT)
def reject(
    kind: ContentKind,
    version_id: uuid.UUID,
    body: RejectRequest,
    approver: SignedIn,
    reviews: ReviewsDep,
) -> None:
    """Say why in the note. An earlier approved version stays live."""
    with _explained():
        service.reject(
            reviews,
            kind,
            version_id,
            seen=body.updated_at,
            approver=approver.id,
            note=body.note,
        )


@approvers.get("/concepts/{concept}/live-set")
def read_live_set(concept: str, reviews: ReviewsDep) -> LiveSetResponse:
    """Which Content Set students see for this Concept, and every set it can switch to."""
    with _explained():
        live = service.live_set(reviews, concept)
    return LiveSetResponse(
        live=live.name,
        sets=[
            AvailableSet(content_set=name, approved_problems=problems)
            for name, problems in live.sets
        ],
        changes=[
            LiveSetChangeResponse.model_validate(change, from_attributes=True)
            for change in live.changes
        ],
    )


@approvers.put("/concepts/{concept}/live-set", status_code=status.HTTP_204_NO_CONTENT)
def switch_live_set(
    concept: str, body: SwitchRequest, approver: SignedIn, reviews: ReviewsDep, cache: CacheDep
) -> None:
    """Show students another set for this Concept. The old set is kept, so you can switch back."""
    with _explained():
        service.switch_live_set(reviews, concept, body.content_set, changed_by=approver.id)
    cache.forget(CATALOGUE)
