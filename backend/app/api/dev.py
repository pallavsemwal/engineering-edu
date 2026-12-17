"""Pages for trying the API by hand. Only exist when PROVEIT_ENV is local."""

from html import escape
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from app.core.config import settings

router = APIRouter(prefix="/dev", include_in_schema=False)


@router.get("/sign-in")
def try_sign_in() -> HTMLResponse:
    return _page("dev_sign_in.html")


@router.get("/consent")
def try_consent() -> HTMLResponse:
    """Where the link in a Guardian's email leads during development."""
    return _page("dev_consent.html")


def _page(name: str) -> HTMLResponse:
    html = (Path(__file__).parent / name).read_text("utf-8")
    return HTMLResponse(html.replace("CLIENT_ID", escape(settings.google_client_id)))
