from fastapi import FastAPI

from app.api import (
    attempts,
    auth,
    catalogue,
    consent,
    content,
    dev,
    guardian,
    health,
    images,
    me,
    plans,
    playground,
    reviews,
    staff,
    tutor,
)
from app.core.config import settings
from app.core.errors import ErrorResponse, add_error_handlers
from app.core.lifespan import lifespan
from app.core.logs import configure_logs
from app.core.requests import RequestMiddleware


def create_app() -> FastAPI:
    configure_logs()
    app = FastAPI(
        title="ProveIt API",
        version="0.1.0",
        lifespan=lifespan,
        responses={"default": {"model": ErrorResponse, "description": "Any error"}},
    )
    add_error_handlers(app)
    app.add_middleware(RequestMiddleware)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(me.router)
    app.include_router(consent.router)
    app.include_router(guardian.router)
    app.include_router(staff.any_staff)
    app.include_router(staff.admins)
    app.include_router(content.authors)
    app.include_router(reviews.writers)
    app.include_router(reviews.approvers)
    app.include_router(catalogue.router)
    app.include_router(plans.students)
    app.include_router(attempts.router)
    app.include_router(tutor.router)
    app.include_router(plans.approvers)
    app.include_router(plans.admins)
    if settings.env == "local":
        app.include_router(dev.router)
        app.include_router(images.router)
        app.include_router(playground.router)
    return app


app = create_app()
