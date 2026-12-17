"""Give each request an ID, log it without personal data, and catch crashes."""

import time
import uuid
from http import HTTPStatus

import structlog
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import error_response

logger = structlog.get_logger(__name__)


class RequestMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        # Always our own ID: one sent by the caller could contain anything, and it goes in logs.
        request_id = uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        started = time.perf_counter()
        status: int | None = None

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["x-request-id"] = request_id
            await send(message)

        with structlog.contextvars.bound_contextvars(request_id=request_id):
            try:
                await self._app(scope, receive, send_with_id)
            except Exception:
                # Not raised again: the web server would print the full message.
                logger.exception("request crashed", route=_route(scope))
                if status is None:
                    response = error_response(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        code="internal_error",
                        message="Something went wrong. Please try again.",
                        request_id=request_id,
                    )
                    await response(scope, receive, send_with_id)
            logger.info(
                "request",
                method=scope["method"],
                route=_route(scope),
                status=status,
                duration_ms=round((time.perf_counter() - started) * 1000, 1),
            )


def _route(scope: Scope) -> str:
    """The route's pattern, such as /students/{id}. The real address can hold personal data."""
    return getattr(scope.get("route"), "path", "unknown")
