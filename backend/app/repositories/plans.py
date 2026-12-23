import uuid
from datetime import datetime

from sqlmodel import Session, SQLModel, col, select

from app.models.accounts import Account
from app.models.content import Concept
from app.models.plans import FreeConceptChange, PremiumAccess, PremiumChange


class PlanRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_account(self, account_id: uuid.UUID, *, lock: bool = False) -> Account | None:
        return self._session.get(
            Account, account_id, with_for_update=lock or None, populate_existing=lock
        )

    def get_premium(self, account_id: uuid.UUID) -> PremiumAccess | None:
        return self._session.get(PremiumAccess, account_id)

    def concept_and_premium(
        self, concept_code: str, account_id: uuid.UUID
    ) -> tuple[Concept, datetime | None] | None:
        """The Concept, and until when this student has Premium. One query, for every request."""
        row = self._session.exec(
            select(Concept, PremiumAccess.ends_at)
            .join(PremiumAccess, col(PremiumAccess.account_id) == account_id, isouter=True)
            .where(col(Concept.code) == concept_code)
        ).first()
        return None if row is None else (row[0], row[1])

    def list_premium_changes(self, account_id: uuid.UUID, *, limit: int) -> list[PremiumChange]:
        """Newest first."""
        statement = (
            select(PremiumChange)
            .where(col(PremiumChange.account_id) == account_id)
            .order_by(col(PremiumChange.id).desc())
            .limit(limit)
        )
        return list(self._session.exec(statement))

    def get_concept(self, code: str, *, lock: bool = False) -> Concept | None:
        return self._session.get(
            Concept, code, with_for_update=lock or None, populate_existing=lock
        )

    def list_free_changes(self, concept_code: str, *, limit: int) -> list[FreeConceptChange]:
        """Newest first."""
        statement = (
            select(FreeConceptChange)
            .where(col(FreeConceptChange.concept_code) == concept_code)
            .order_by(col(FreeConceptChange.id).desc())
            .limit(limit)
        )
        return list(self._session.exec(statement))

    def add(self, row: SQLModel) -> None:
        self._session.add(row)

    def delete(self, row: SQLModel) -> None:
        self._session.delete(row)

    def commit(self) -> None:
        self._session.commit()
