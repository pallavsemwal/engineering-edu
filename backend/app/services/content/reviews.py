"""Edit, approve or reject drafts, and choose which Content Set is live for a Concept."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.models.content import (
    ConceptVersion,
    ContentKind,
    ContentReview,
    ContentStatus,
    LiveSetChange,
    ProblemVersion,
)
from app.repositories.reviews import Found, ReviewRepository, Version
from app.services.content.checks import check_concept, check_problem
from app.services.content.format import ConceptContent, to_saved
from app.services.content.images import images_in
from app.services.content.sources import Document
from app.services.content.yaml_files import show

MAX_CHANGES = 50


class NotFound(Exception):
    pass


class OwnWork(Exception):
    """Whoever wrote or changed a draft can't approve it (ADR-0005)."""


class NotPossible(Exception):
    """It can't be done now. The message is safe to show."""


class NotValid(Exception):
    """The edited content has errors. The message is safe to show."""


@dataclass(frozen=True)
class LiveSet:
    name: str | None
    sets: list[tuple[str, int]]  # each set it can switch to, and its approved Problems
    changes: list[LiveSetChange]


def get_version(reviews: ReviewRepository, kind: ContentKind, version_id: uuid.UUID) -> Found:
    found = reviews.find(kind, version_id)
    if found is None:
        raise NotFound
    return found


def approve(
    reviews: ReviewRepository,
    kind: ContentKind,
    version_id: uuid.UUID,
    *,
    seen: datetime,
    approver: uuid.UUID,
) -> None:
    found = _lock_draft(reviews, kind, version_id, seen)
    version = found.version
    if approver in version.contributors:
        raise OwnWork
    if isinstance(version, ProblemVersion):
        _check_problem_can_go_live(reviews, found, version.images)
    else:
        _check_concept_can_go_live(reviews, found)
    _decide(reviews, kind, found, ContentStatus.APPROVED, approver, "")
    if isinstance(version, ConceptVersion):
        concept = reviews.get_concept(found.concept_code, lock=True)
        if concept is not None and concept.live_set_id is None:
            # The first approved set goes live by itself. Replacing it later is a separate choice.
            concept.live_set_id = found.set_id
            _record_live(reviews, found.concept_code, None, found.set_name, approver)
    reviews.commit()


def reject(
    reviews: ReviewRepository,
    kind: ContentKind,
    version_id: uuid.UUID,
    *,
    seen: datetime,
    approver: uuid.UUID,
    note: str,
) -> None:
    found = _lock_draft(reviews, kind, version_id, seen)
    _decide(reviews, kind, found, ContentStatus.REJECTED, approver, note)
    reviews.commit()


def edit(
    reviews: ReviewRepository,
    kind: ContentKind,
    version_id: uuid.UUID,
    content: dict[str, Any],
    *,
    seen: datetime,
    editor: uuid.UUID,
) -> Found:
    """Change a draft. Anything already decided stays as it is, and gets a new draft instead."""
    found = _lock(reviews, kind, version_id, seen)
    current = found.version
    if not reviews.is_newest(current):
        raise NotPossible("There is a newer version. Edit that one.")
    saved = _check(kind, content, found.code)
    images = _stored_images(saved, current.images) if isinstance(current, ProblemVersion) else {}
    now = datetime.now(UTC)
    changed: Version
    if current.status == ContentStatus.DRAFT:
        changed = current
        changed.content, changed.updated_at = saved, now
        changed.contributors = add_contributor(changed.contributors, editor)
    else:
        common: dict[str, Any] = {
            "version": current.version + 1,
            "content": saved,
            "created_by": editor,
            "contributors": [editor],
        }
        changed = (
            ConceptVersion(content_set_id=found.set_id, concept_code=found.concept_code, **common)
            if isinstance(current, ConceptVersion)
            else ProblemVersion(
                problem_id=current.problem_id, type=current.type, difficulty=1, **common
            )
        )
        reviews.add(changed)
    if isinstance(changed, ProblemVersion):
        changed.type, changed.difficulty = saved["type"], saved["difficulty"]
        changed.images = images
    changed_id = changed.id
    reviews.commit()
    return get_version(reviews, kind, changed_id)


def add_contributor(contributors: list[uuid.UUID], person: uuid.UUID) -> list[uuid.UUID]:
    return contributors if person in contributors else [*contributors, person]


def live_set(reviews: ReviewRepository, concept_code: str) -> LiveSet:
    concept = reviews.get_concept(concept_code)
    if concept is None:
        raise NotFound
    sets = reviews.sets_with_concept(concept_code)
    # The live set is always approved, so it is in the list.
    live = next((name for set_id, name, _ in sets if set_id == concept.live_set_id), None)
    return LiveSet(
        name=live,
        sets=[(name, problems) for _, name, problems in sets],
        changes=reviews.list_live_changes(concept_code, limit=MAX_CHANGES),
    )


def switch_live_set(
    reviews: ReviewRepository, concept_code: str, set_name: str, *, changed_by: uuid.UUID
) -> None:
    """Students see the new set at once. The old one is kept, so this can be undone."""
    concept = reviews.get_concept(concept_code, lock=True)
    if concept is None:
        raise NotFound
    sets = {name: set_id for set_id, name, _ in reviews.sets_with_concept(concept_code)}
    if set_name not in sets:
        raise NotPossible("This Concept isn't approved in that Content Set yet.")
    if sets[set_name] != concept.live_set_id:
        old = next((name for name, set_id in sets.items() if set_id == concept.live_set_id), None)
        concept.live_set_id = sets[set_name]
        _record_live(reviews, concept_code, old, set_name, changed_by)
    reviews.commit()


def _lock(
    reviews: ReviewRepository, kind: ContentKind, version_id: uuid.UUID, seen: datetime
) -> Found:
    """Make sure this is still what they were looking at."""
    reviews.lock_set(get_version(reviews, kind, version_id).set_id)
    found = reviews.find(kind, version_id, fresh=True)
    if found is None or found.version.updated_at != seen:
        raise NotPossible("This has changed since you opened it. Please look at it again.")
    return found


def _lock_draft(
    reviews: ReviewRepository, kind: ContentKind, version_id: uuid.UUID, seen: datetime
) -> Found:
    found = _lock(reviews, kind, version_id, seen)
    if found.version.status != ContentStatus.DRAFT:
        raise NotPossible(f"This version is already {found.version.status}.")
    return found


def _decide(
    reviews: ReviewRepository,
    kind: ContentKind,
    found: Found,
    decision: ContentStatus,
    reviewer: uuid.UUID,
    note: str,
) -> None:
    found.version.status = decision
    reviews.add(
        ContentReview(
            kind=kind,
            version_id=found.version.id,
            code=found.code,
            version=found.version.version,
            decision=decision,
            reviewed_by=reviewer,
            note=note,
        )
    )


def _record_live(
    reviews: ReviewRepository, code: str, old: str | None, new: str, changed_by: uuid.UUID
) -> None:
    reviews.add(LiveSetChange(concept_code=code, from_set=old, to_set=new, changed_by=changed_by))


def _check_problem_can_go_live(
    reviews: ReviewRepository, found: Found, images: dict[str, str]
) -> None:
    content = found.version.content
    missing_images = {name for _, name in images_in(content)} - images.keys()
    if missing_images:
        raise NotPossible(f"Upload it again with {', '.join(sorted(missing_images))}.")
    concept = reviews.approved_concept(found.set_id, found.concept_code)
    if concept is None:
        raise NotPossible("Approve the Concept first, in the same Content Set.")
    missing = _codes(content) - _codes(concept.content)
    if missing:
        raise NotPossible(f"The approved Concept doesn't list {', '.join(sorted(missing))}.")


def _check_concept_can_go_live(reviews: ReviewRepository, found: Found) -> None:
    approved = reviews.approved_mistakes(found.set_id, found.concept_code)
    used = {mistake["code"] for mistakes in approved for mistake in mistakes}
    missing = used - _codes(found.version.content)
    if missing:
        raise NotPossible(f"Approved Problems still use {', '.join(sorted(missing))}.")


def _codes(content: dict[str, Any]) -> set[str]:
    return {mistake["code"] for mistake in content["misconceptions"]}


def _stored_images(content: dict[str, Any], images: dict[str, str]) -> dict[str, str]:
    """The images this content uses. Raises NotValid if one was never uploaded."""
    used = {}
    for path, name in images_in(content):
        if name not in images:
            raise NotValid(f"{show(path)}: {name} hasn't been uploaded with this Problem.")
        used[name] = images[name]
    return used


def _check(kind: ContentKind, content: dict[str, Any], code: str) -> dict[str, Any]:
    """The same checks as an upload."""
    data = content | {"review": {"status": "draft"}}
    checked: Any
    if kind == ContentKind.CONCEPTS:
        checked, issues = check_concept(Document("", "concept", data))
    else:
        checked, issues = check_problem(Document("", "problem", data | {"version": 1}))
    errors = [f"{each.field}: {each.message}" for each in issues if each.level == "error"]
    if checked is None or errors:
        raise NotValid(" ".join(errors[:5]))
    if code != (checked.concept if isinstance(checked, ConceptContent) else checked.id):
        raise NotValid("The code can't change. Upload new content instead.")
    return to_saved(checked)
