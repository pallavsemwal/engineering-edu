from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel

from app.repositories.health import HealthRepository
from app.services.health import CheckResult, check_services

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: str


class ReadinessResponse(BaseModel):
    status: Literal["ok", "unavailable"]
    checks: dict[str, CheckResult]


def get_health_repository(request: Request) -> HealthRepository:
    return HealthRepository(request.app.state.engine, request.app.state.redis)


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Liveness probe. Touches no database, so it stays cheap under load."""
    return HealthResponse(status="ok")


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse}},
)
async def ready(
    repository: Annotated[HealthRepository, Depends(get_health_repository)], response: Response
) -> ReadinessResponse:
    """Readiness probe. Says whether Postgres and Redis answer, and names any that don't."""
    checks = await check_services(repository)
    if "failed" in checks.values():
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadinessResponse(status="unavailable", checks=checks)
    return ReadinessResponse(status="ok", checks=checks)
