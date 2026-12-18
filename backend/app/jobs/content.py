import asyncio
import uuid
from typing import Any

from app.services.content.imports import run_import


async def import_content(ctx: dict[str, Any], import_id: str) -> None:
    await asyncio.to_thread(run_import, ctx["engine"], uuid.UUID(import_id))
