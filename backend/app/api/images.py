"""Opens links to images kept in a folder. Only for development: elsewhere, storage does this."""

from pathlib import PurePath
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status

from app.core.storage import TYPES, FolderStorage

router = APIRouter(prefix="/v1/images", tags=["images"])

SAFE = {
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "private, max-age=600",
}


@router.get("/{name}", response_class=Response)
def open_image(
    name: str,
    expires: Annotated[str, Query(max_length=20)] = "",
    signature: Annotated[str, Query(max_length=100)] = "",
) -> Response:
    """Needs no sign-in: the link itself is the permission."""
    data = FolderStorage().open(name, expires, signature)
    if data is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "This link is wrong or has expired. Load the page again."
        )
    return Response(data, media_type=TYPES[PurePath(name).suffix], headers=SAFE)
