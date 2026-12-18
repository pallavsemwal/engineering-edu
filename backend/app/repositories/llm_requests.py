from sqlmodel import Session

from app.models.llm import LLMRequest


class LLMRequestRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, request: LLMRequest) -> None:
        self._session.add(request)
