import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import DateTime
from sqlmodel import Field, SQLModel


class LLMRequest(SQLModel, table=True):
    """What one AI request used and cost. Never holds the conversation or who it was for."""

    __tablename__ = "llm_requests"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True), index=True
    )
    job: str
    provider: str
    model: str
    outcome: str
    tries: int = 0
    duration_ms: int = 0
    # Unknown when the provider never answered.
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_inr: Decimal | None = Field(default=None, max_digits=12, decimal_places=6)
