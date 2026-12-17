from fastapi import FastAPI

from app.api import auth, dev, health, me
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
    if settings.env == "local":
        app.include_router(dev.router)
    return app


app = create_app()
