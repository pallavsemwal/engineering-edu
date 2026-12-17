import asyncio
import uuid
from typing import Any

from app.services import consent


async def send_guardian_request(ctx: dict[str, Any], request_id: str) -> None:
    await asyncio.to_thread(consent.send_request_email, ctx["engine"], uuid.UUID(request_id))


async def forget_guardian_addresses(ctx: dict[str, Any]) -> None:
    await asyncio.to_thread(consent.forget_expired_addresses, ctx["engine"])
