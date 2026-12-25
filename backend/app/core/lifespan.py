from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from arq import ArqRedis
from fastapi import FastAPI
from sqlalchemy import create_engine

from app.core.config import settings
from app.core.database import CONNECT_TIMEOUT_SECONDS
from app.services.playground.recorder import RecordingDesk
from app.services.tutor.desk import TutorDesk, open_desk


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Create the shared connection pools at startup and close them at shutdown.

    Neither connects yet, so the app still starts when a service is down.
    """
    app.state.engine = create_engine(
        settings.database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
    )
    app.state.redis = ArqRedis.from_url(
        settings.redis_url, socket_connect_timeout=CONNECT_TIMEOUT_SECONDS
    )
    desk = RecordingDesk if settings.env == "local" else TutorDesk
    async with open_desk(app.state.engine, desk) as app.state.tutor:
        yield
    await app.state.redis.aclose()
    app.state.engine.dispose()
