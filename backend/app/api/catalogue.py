"""What ProveIt covers. Public, so it never shows questions, answers, Hints or Likely Mistakes.

Each Chapter's or Concept's whole list is cached, and pages are cut from it.
"""

from collections.abc import Callable
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, Field

from app.core.cache import Cache, CacheDep
from app.core.database import SessionDep
from app.repositories.catalogue import CatalogueRepository, Row

CATALOGUE = "catalogue"  # the cache group; anything that changes what is live forgets it

router = APIRouter(prefix="/v1/catalogue", tags=["catalogue"])

Code = Annotated[str, Path(max_length=200)]
After = Annotated[str | None, Query(max_length=200, description="The 'next' of the last page")]
Limit = Annotated[int, Query(ge=1, le=100)]


def get_catalogue(session: SessionDep) -> CatalogueRepository:
    return CatalogueRepository(session)


CatalogueDep = Annotated[CatalogueRepository, Depends(get_catalogue)]


class ChapterSummary(BaseModel):
    code: str
    name: str
    unit: str
    subject: str
    concepts: int = Field(description="How many Concepts there are to see")


class ConceptSummary(BaseModel):
    code: str
    name: str
    problems: int = Field(description="How many Problems there are to see")
    free: bool = Field(description="Students on Free can use it. Others need Premium")


class ProblemSummary(BaseModel):
    code: str
    type: Literal["numeric", "mcq_single", "mcq_multi"]
    difficulty: int = Field(description="1 (easy) to 5 (hard)")
    estimated_minutes: float


class Page[Item: BaseModel](BaseModel):
    items: list[Item]
    next: str | None = Field(description="Send as 'after' to get the next page")


@router.get("/chapters")
def list_chapters(
    catalogue: CatalogueDep, cache: CacheDep, after: After = None, limit: Limit = 50
) -> Page[ChapterSummary]:
    """Every Chapter, with its Subject and Unit. Needs no sign-in."""
    rows = cache.get_or_make(CATALOGUE, "chapters", catalogue.chapters)
    return Page[ChapterSummary](**_page(rows, after, limit))


@router.get("/chapters/{chapter}/concepts")
def list_concepts(
    chapter: Code,
    catalogue: CatalogueDep,
    cache: CacheDep,
    after: After = None,
    limit: Limit = 50,
) -> Page[ConceptSummary]:
    """The Concepts in a Chapter. Needs no sign-in."""
    rows = _cached(cache, f"chapter:{chapter}", lambda: catalogue.concepts(chapter))
    if not rows:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chapter not found.")
    return Page[ConceptSummary](**_page(rows, after, limit))


@router.get("/concepts/{concept}/problems")
def list_problems(
    concept: Code,
    catalogue: CatalogueDep,
    cache: CacheDep,
    after: After = None,
    limit: Limit = 50,
) -> Page[ProblemSummary]:
    """How many Problems a Concept has, and what kind. Needs no sign-in."""
    rows = _cached(cache, f"concept:{concept}", lambda: catalogue.problems(concept))
    if not rows and not catalogue.is_visible(concept):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Concept not found.")
    return Page[ProblemSummary](**_page(rows, after, limit))


def _cached(cache: Cache, key: str, make: Callable[[], list[Row]]) -> list[Row]:
    return cache.get_or_make(CATALOGUE, key, make)


def _page(rows: list[Row], after: str | None, limit: int) -> dict[str, Any]:
    rest = [row for row in rows if after is None or row["code"] > after]
    return {
        "items": rest[:limit],
        "next": rest[limit - 1]["code"] if len(rest) > limit else None,
    }
