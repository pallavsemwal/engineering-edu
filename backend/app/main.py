from fastapi import FastAPI

from app.api import health
from app.core.lifespan import lifespan


def create_app() -> FastAPI:
    app = FastAPI(title="ProveIt API", version="0.1.0", lifespan=lifespan)
    app.include_router(health.router)
    return app


app = create_app()
