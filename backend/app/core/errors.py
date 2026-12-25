"""Turn every error into one shape: code, message and request ID."""

from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException


class ErrorResponse(BaseModel):
    code: str
    message: str
    request_id: str


class CodedError(HTTPException):
    """An error that apps must tell apart from others with the same status."""

    def __init__(
        self, status_code: int, code: str, message: str, headers: dict[str, str] | None = None
    ) -> None:
        super().__init__(status_code, message, headers)
        self.code = code


def add_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(HTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _invalid_request)


def error_response(
    status: int,
    *,
    code: str,
    message: str,
    request_id: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = ErrorResponse(code=code, message=message, request_id=request_id)
    return JSONResponse(body.model_dump(), status_code=status, headers=headers)


def _http_error(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, HTTPException)  # noqa: S101 - narrows the type for mypy
    return error_response(
        error.status_code,
        code=error.code
        if isinstance(error, CodedError)
        else HTTPStatus(error.status_code).name.lower(),
        message=error.detail,
        request_id=request.state.request_id,
        headers=dict(error.headers) if error.headers else None,
    )


def _invalid_request(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, RequestValidationError)  # noqa: S101 - narrows the type for mypy
    # Name the fields only: the full error repeats what the person sent.
    fields = sorted({".".join(str(part) for part in item["loc"]) for item in error.errors()})
    return error_response(
        HTTPStatus.UNPROCESSABLE_ENTITY,
        code="invalid_request",
        message=f"Missing or invalid: {', '.join(fields)}",
        request_id=request.state.request_id,
    )
