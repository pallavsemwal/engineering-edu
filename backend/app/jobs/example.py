from typing import Any


async def ping(ctx: dict[str, Any]) -> str:
    """The smallest possible job. Queue it to check that the worker is running."""
    return "pong"
