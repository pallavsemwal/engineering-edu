from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from redis.asyncio import Redis
from sqlalchemy import create_engine

from app.core.config import settings

CONNECT_TIMEOUT_SECONDS = 2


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
    app.state.redis = Redis.from_url(
        settings.redis_url, socket_connect_timeout=CONNECT_TIMEOUT_SECONDS
    )
    yield
    await app.state.redis.aclose()
    app.state.engine.dispose()
