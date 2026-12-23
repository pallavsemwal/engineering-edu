"""Import an upload: read every file, check it all, then save everything or nothing."""

import dataclasses
import uuid
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import Engine
from sqlmodel import Session

from app.core.storage import open_storage
from app.models.content import (
    ConceptVersion,
    ContentImport,
    ContentStatus,
    ImportStatus,
    Problem,
    ProblemVersion,
)
from app.repositories.content import ContentRepository
from app.services.content.checks import check_concept, check_problem, issue
from app.services.content.format import ConceptContent, to_saved
from app.services.content.format import Problem as ProblemContent
from app.services.content.images import check_image, images_in
from app.services.content.reviews import add_contributor
from app.services.content.sources import (
    CONCEPT_FILE,
    SOURCES,
    DamagedZip,
    Document,
    Issue,
    Upload,
)
from app.services.content.yaml_files import NotReadable

MAX_ISSUES = 500  # in a report

FINISHED = (ImportStatus.IMPORTED, ImportStatus.REFUSED)


class UnknownSource(Exception):
    pass


class NotAZip(Exception):
    pass


class _Refused(Exception):
    """Undoes everything this import has saved so far."""


@dataclass
class _Batch:
    """Everything one upload holds, and what we found."""

    concepts: list[tuple[Document, ConceptContent]] = field(default_factory=list)
    problems: list[tuple[Document, ProblemContent]] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    concept_counts: Counter[str] = field(default_factory=Counter)
    problem_counts: Counter[str] = field(default_factory=Counter)
    images: dict[str, dict[str, str]] = field(default_factory=dict)  # by Problem file
    to_store: list[tuple[Document, dict[str, str]]] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return any(each.level == "error" for each in self.issues)


def start_import(
    content: ContentRepository,
    archive: bytes,
    *,
    content_set: str,
    source: str,
    unit: str | None,
    uploaded_by: uuid.UUID,
) -> ContentImport:
    """Keep the upload for the background job."""
    if source not in SOURCES:
        raise UnknownSource
    try:
        Upload(archive)
    except DamagedZip as error:
        raise NotAZip from error
    upload = ContentImport(
        content_set=content_set, source=source, unit=unit, uploaded_by=uploaded_by, archive=archive
    )
    content.add(upload)
    content.commit()
    return upload


def run_import(engine: Engine, import_id: uuid.UUID) -> None:
    """Safe to run again: a finished import does nothing."""
    with Session(engine) as session:
        content = ContentRepository(session)
        upload = content.get_import(import_id, lock=True)
        if upload is None or upload.status in FINISHED or upload.archive is None:
            return
        try:
            batch = _read(upload.archive, upload.source)
            try:
                with content.undo_on_error():
                    _save(content, upload, batch)
                    if batch.has_errors:
                        raise _Refused
                    _store_images(batch)
                upload.status = ImportStatus.IMPORTED
            except _Refused:
                upload.status = ImportStatus.REFUSED
        except Exception:
            content.rollback()
            _mark_failed(content, import_id)
            raise
        upload.report = _report(batch)
        upload.archive = None
        upload.finished_at = datetime.now(UTC)
        content.commit()


def _mark_failed(content: ContentRepository, import_id: uuid.UUID) -> None:
    upload = content.get_import(import_id, lock=True)
    if upload is not None and upload.status not in FINISHED:
        upload.status = ImportStatus.FAILED
        content.commit()


def _read(archive: bytes, source: str) -> _Batch:
    batch = _Batch()
    try:
        for found in SOURCES[source](Upload(archive)):
            if isinstance(found, Issue):
                batch.issues.append(found)
            elif found.kind == "concept":
                concept, issues = check_concept(found)
                batch.issues += issues
                if concept is not None:
                    batch.concepts.append((found, concept))
            else:
                problem, issues = check_problem(found)
                batch.issues += issues
                if problem is not None:
                    batch.problems.append((found, problem))
                    _check_images(batch, found, problem)
    except DamagedZip:
        return _Batch(issues=[Issue("error", "This zip file is damaged or has a password.")])
    _refuse_repeats(batch, ((document, concept.concept) for document, concept in batch.concepts))
    _refuse_repeats(batch, ((document, problem.id) for document, problem in batch.problems))
    return batch


def _check_images(batch: _Batch, document: Document, problem: ProblemContent) -> None:
    """Work out where each image will be stored. Its contents aren't kept: together they can be
    far larger than the zip."""
    stored = batch.images[document.file] = {}
    for path, name in images_in(to_saved(problem)):
        try:
            data = document.image(name)
            if data is None:
                raise NotReadable(
                    f"{name} isn't in the upload. Put it in the same folder as this file."
                )
            stored[name] = check_image(name, data)
        except NotReadable as error:
            batch.issues.append(issue(document, path, error.message))


def _store_images(batch: _Batch) -> None:
    """Before saving, so a Problem never points at an image that isn't there."""
    storage = open_storage()
    for document, images in batch.to_store:
        for name, stored in images.items():
            data = document.image(name)
            if data is not None:  # always true: it was read once already
                storage.put(stored, data)


def _refuse_repeats(batch: _Batch, codes: Iterable[tuple[Document, str]]) -> None:
    first: dict[str, str] = {}
    for document, code in codes:
        if code in first:
            where = ("concept",) if document.kind == "concept" else ("id",)
            batch.issues.append(issue(document, where, f"{code} is also in {first[code]}."))
        first.setdefault(code, document.file)


def _save(content: ContentRepository, upload: ContentImport, batch: _Batch) -> None:
    """Also finds the errors that depend on other files or on what is already saved."""
    # An error in a Concept file must not also blame every Problem that uses it.
    concepts_known = not any(
        each.level == "error" and (each.file or "").endswith(CONCEPT_FILE) for each in batch.issues
    )
    set_id = content.lock_set(upload.content_set)
    _save_places(content, upload, batch)
    if batch.has_errors and not concepts_known:
        return
    used = {concept.concept for _, concept in batch.concepts}
    used |= {problem.concept for _, problem in batch.problems}
    newest = {each.concept_code: each for each in content.newest_concepts(set_id, used)}
    _warn_about_missing_concepts(content, batch)
    _save_concepts(content, upload, batch, set_id, newest)
    _check_mistake_codes(batch, newest)
    if not batch.has_errors:
        _save_problems(content, upload, batch, set_id)


def _save_places(content: ContentRepository, upload: ContentImport, batch: _Batch) -> None:
    """A Subject or Chapter keeps its first name, and a Chapter its first Unit."""
    codes = [concept.concept.split(".") for _, concept in batch.concepts]
    subjects = content.subject_names({code[0] for code in codes})
    chapters = content.chapter_places({".".join(code[:2]) for code in codes})
    for document, concept in batch.concepts:
        subject_code, chapter_code = (
            concept.concept.split(".")[0],
            concept.concept.rpartition(".")[0],
        )
        unit = concept.unit or upload.unit
        if chapter_code not in chapters:
            if unit is None:
                message = "Which Unit is this Chapter in? Add a unit field, or give it on upload."
                batch.issues.append(issue(document, ("unit",), message))
            else:
                if subject_code not in subjects:
                    content.save_subject(subject_code, concept.subject)
                    subjects[subject_code] = concept.subject
                content.save_chapter(
                    chapter_code, concept.chapter, subject_code=subject_code, unit=unit
                )
            # Also when there is an error, so that 39 files don't all report the same one.
            chapters[chapter_code] = (concept.chapter, unit or "")
        chapter, current_unit = chapters[chapter_code]
        for name, given, kept in (
            ("subject", concept.subject, subjects.get(subject_code, concept.subject)),
            ("chapter", concept.chapter, chapter),
            ("unit", unit or current_unit, current_unit),
        ):
            if given != kept:
                message = f'This is already called "{kept}" here, and stays that way.'
                batch.issues.append(issue(document, (name,), message, "warning"))
        if not batch.has_errors:
            content.save_concept(concept.concept, chapter_code=chapter_code)


def _warn_about_missing_concepts(content: ContentRepository, batch: _Batch) -> None:
    mentioned = [
        (document, ("prerequisites", number), code)
        for document, concept in batch.concepts
        for number, code in enumerate(concept.prerequisites)
    ] + [
        (document, ("also_tests", number), code)
        for document, problem in batch.problems
        for number, code in enumerate(problem.also_tests)
    ]
    known = {concept.concept for _, concept in batch.concepts}
    known |= content.existing_concepts({code for _, _, code in mentioned})
    for document, path, code in mentioned:
        if code not in known:
            message = f"{code} has no Concept file yet."
            batch.issues.append(issue(document, path, message, "warning"))


def _save_concepts(
    content: ContentRepository,
    upload: ContentImport,
    batch: _Batch,
    set_id: uuid.UUID,
    newest: dict[str, ConceptVersion],
) -> None:
    """Updates `newest`. Concept files have no version number, so we count for them."""
    now = datetime.now(UTC)
    for _, concept in batch.concepts:
        saved, current = to_saved(concept), newest.get(concept.concept)
        if current is not None and current.content == saved:
            batch.concept_counts["unchanged"] += 1
        elif current is not None and current.status == ContentStatus.DRAFT:
            current.content, current.updated_at = saved, now
            current.contributors = add_contributor(current.contributors, upload.uploaded_by)
            batch.concept_counts["updated"] += 1
        else:
            added = ConceptVersion(
                content_set_id=set_id,
                concept_code=concept.concept,
                version=current.version + 1 if current else 1,
                content=saved,
                created_by=upload.uploaded_by,
                contributors=[upload.uploaded_by],
            )
            newest[concept.concept] = added
            if not batch.has_errors:
                content.add(added)
            batch.concept_counts["updated" if current else "created"] += 1


def _check_mistake_codes(batch: _Batch, concepts: dict[str, ConceptVersion]) -> None:
    wrong_concept = {each.file for each in batch.issues if each.field == "concept"}
    for document, problem in batch.problems:
        if document.file in wrong_concept:
            continue  # already reported
        concept = concepts.get(problem.concept)
        if concept is None:
            message = f"{problem.concept} has no {CONCEPT_FILE} in this Content Set. Add it first."
            batch.issues.append(issue(document, ("concept",), message))
            continue
        allowed = {mistake["code"] for mistake in concept.content["misconceptions"]}
        for number, mistake in enumerate(problem.misconceptions):
            if mistake.code not in allowed:
                message = f"{mistake.code} isn't listed in the {CONCEPT_FILE} of this concept."
                path = ("misconceptions", number, "code")
                batch.issues.append(issue(document, path, message))


def _save_problems(
    content: ContentRepository, upload: ContentImport, batch: _Batch, set_id: uuid.UUID
) -> None:
    existing = {
        each.code: each for each in content.problems(set_id, {p.id for _, p in batch.problems})
    }
    versions = content.problem_versions({each.id for each in existing.values()})
    newest = {each.problem_id: each for each in versions}  # the last one wins, and it's the newest
    now = datetime.now(UTC)
    added: list[Problem] = []
    added_versions: list[ProblemVersion] = []
    for document, problem in batch.problems:
        saved, images = to_saved(problem), batch.images[document.file]
        row = existing.get(problem.id)
        current = newest.get(row.id) if row else None
        if row is None:
            row = Problem(content_set_id=set_id, code=problem.id, concept_code=problem.concept)
            added.append(row)
        if current is not None:
            same = current.content == saved and current.images == images
            if same and current.version == problem.version:
                batch.problem_counts["unchanged"] += 1
                continue
            is_draft = current.status == ContentStatus.DRAFT
            if problem.version < current.version or (
                problem.version == current.version and not is_draft
            ):
                message = (
                    f"Version {current.version} was already {current.status}, so it can't change. "
                    f"Add 1 to the version."
                    if not is_draft
                    else f"The newest version is {current.version}. Use that number or higher."
                )
                batch.issues.append(issue(document, ("version",), message))
                continue
            if is_draft:
                current.version, current.content = problem.version, saved
                current.type, current.difficulty = problem.type, problem.difficulty
                current.images, current.updated_at = images, now
                current.contributors = add_contributor(current.contributors, upload.uploaded_by)
                batch.to_store.append((document, images))
                batch.problem_counts["updated"] += 1
                continue
        added_versions.append(
            ProblemVersion(
                problem_id=row.id,
                version=problem.version,
                type=problem.type,
                difficulty=problem.difficulty,
                content=saved,
                images=images,
                created_by=upload.uploaded_by,
                contributors=[upload.uploaded_by],
            )
        )
        batch.to_store.append((document, images))
        batch.problem_counts["updated" if current else "created"] += 1
    if not batch.has_errors:
        content.add(*added)
        content.add(*added_versions)


def _report(batch: _Batch) -> dict[str, object]:
    issues = sorted(
        batch.issues,
        key=lambda each: (each.level, each.file or "", each.line or 0, each.field or ""),
    )
    levels = Counter(each.level for each in issues)
    saved = not batch.has_errors

    def counts(counter: Counter[str]) -> dict[str, int]:
        return {name: counter[name] * saved for name in ("created", "updated", "unchanged")}

    return {
        "errors": levels["error"],
        "warnings": levels["warning"],
        "concepts": counts(batch.concept_counts),
        "problems": counts(batch.problem_counts),
        "issues": [dataclasses.asdict(each) for each in issues[:MAX_ISSUES]],
    }
