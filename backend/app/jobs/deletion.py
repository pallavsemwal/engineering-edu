import asyncio
from typing import Any

from app.services import deletion


async def delete_accounts(ctx: dict[str, Any]) -> None:
    await asyncio.to_thread(deletion.delete_due_accounts, ctx["engine"])
