import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, StringConstraints

from app.api.signed_in import SignedIn
from app.api.staff_access import needs_role
from app.core.config import settings
from app.core.database import SessionDep
from app.core.queue import QueueDep
from app.models.content import ContentImport, ImportStatus
from app.models.staff import Role
from app.repositories.content import ContentRepository
from app.services.content import imports as service

authors = APIRouter(
    prefix="/v1/staff/content-imports", tags=["content"], dependencies=[needs_role(Role.AUTHOR)]
)

ZIP_BODY = {
    "requestBody": {
        "required": True,
        "content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}},
    }
}


def get_content(session: SessionDep) -> ContentRepository:
    return ContentRepository(session)


ContentDep = Annotated[ContentRepository, Depends(get_content)]


async def read_upload(request: Request) -> bytes:
    """Stop as soon as it's too large, whatever size the sender claims."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > settings.content_upload_max_mb * 1024 * 1024:
            raise HTTPException(
                status.HTTP_413_CONTENT_TOO_LARGE,
                f"The limit is {settings.content_upload_max_mb:g} MB. Upload fewer files at once.",
            )
    return bytes(body)


class IssueResponse(BaseModel):
    level: Literal["error", "warning"]
    message: str
    file: str | None
    field: str | None
    line: int | None


class Counts(BaseModel):
    created: int = 0
    updated: int = 0
    unchanged: int = 0


class Report(BaseModel):
    errors: int = 0
    warnings: int = 0
    concepts: Counts = Counts()
    problems: Counts = Counts()
    issues: list[IssueResponse] = Field(default=[], description="Errors first, up to 500")


class ImportResponse(Report):
    id: uuid.UUID
    status: ImportStatus = Field(
        description="waiting; imported; refused, if the files have errors and nothing was saved;"
        " or failed, if something went wrong on our side"
    )
    content_set: str
    created_at: datetime
    finished_at: datetime | None

    @classmethod
    def of(cls, upload: ContentImport) -> "ImportResponse":
        return cls(
            id=upload.id,
            status=upload.status,
            content_set=upload.content_set,
            created_at=upload.created_at,
            finished_at=upload.finished_at,
            **(upload.report or {}),
        )


@authors.post("", status_code=status.HTTP_202_ACCEPTED, openapi_extra=ZIP_BODY)
def start_import(
    archive: Annotated[bytes, Depends(read_upload)],
    content_set: Annotated[
        str,
        Query(
            max_length=50,
            pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$",
            description="Such as starter or regenerated-v1. Created if it's new",
        ),
    ],
    author: SignedIn,
    content: ContentDep,
    queue: QueueDep,
    unit: Annotated[
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
        | None,
        Query(description="The Unit of any Chapter whose files don't name one"),
    ] = None,
    source: str = "content-pack",
) -> ImportResponse:
    """Upload a zip of content files. They are checked in the background and saved as drafts.

    If any file has an error, nothing is saved. Read the report to see when it's done.
    """
    try:
        upload = service.start_import(
            content,
            archive,
            content_set=content_set,
            source=source,
            unit=unit,
            uploaded_by=author.id,
        )
    except service.UnknownSource as error:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "This source isn't known."
        ) from error
    except service.NotAZip as error:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Upload a zip file of the content folder."
        ) from error
    response = ImportResponse.of(upload)
    queue.add("import_content", str(upload.id))
    return response


@authors.get("/{import_id}")
def read_import(import_id: uuid.UUID, content: ContentDep) -> ImportResponse:
    """How an upload went, with every error and warning."""
    upload = content.get_import(import_id)
    if upload is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Import not found.")
    return ImportResponse.of(upload)
