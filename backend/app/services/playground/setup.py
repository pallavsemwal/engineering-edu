"""A made-up student and sample Problems, so that trying the tutor needs no real account."""

import io
import uuid
import zipfile
from datetime import timedelta
from pathlib import Path

from sqlalchemy import Engine

from app.models.content import ContentKind, ContentStatus, ImportStatus
from app.repositories.accounts import AccountRepository
from app.repositories.consent import ConsentRepository
from app.repositories.content import ContentRepository
from app.repositories.plans import PlanRepository
from app.repositories.reviews import ReviewRepository
from app.services.accounts import NewSession, latest_adult_birthday, start_session, today_in_india
from app.services.consent import agree_for_self
from app.services.consent_notice import VERSION
from app.services.content.imports import run_import, start_import
from app.services.content.reviews import approve
from app.services.plans import grant_premium

SAMPLES = Path(__file__).parent / "content"
CONTENT_SET = "playground"


def make_student(
    accounts: AccountRepository, consent: ConsentRepository, plans: PlanRepository
) -> NewSession:
    """A new adult who has agreed and has Premium, so nothing stands before the tutor."""
    student_id = _make_account(accounts, uuid.uuid4().hex, "Asha Example")
    accounts.set_date_of_birth_once(student_id, latest_adult_birthday())
    accounts.commit()
    account = consent.get_account(student_id)
    if account is None:
        raise RuntimeError("The new student was not saved")
    agree_for_self(consent, account, notice_version=VERSION)
    grant_premium(plans, student_id, today_in_india() + timedelta(days=30), changed_by=student_id)
    return start_session(accounts, student_id)


def load_samples(
    engine: Engine,
    accounts: AccountRepository,
    content: ContentRepository,
    reviews: ReviewRepository,
) -> None:
    """Import and approve the sample Problems. Loading them again changes nothing."""
    # Two people, because nobody can approve their own work.
    author = _make_account(accounts, "author", "Sample Author")
    approver = _make_account(accounts, "approver", "Sample Approver")
    accounts.commit()
    upload = start_import(
        content,
        _zipped_samples(),
        content_set=CONTENT_SET,
        source="content-pack",
        unit=None,
        uploaded_by=author,
    )
    run_import(engine, upload.id)
    content.commit()  # so that the next line reads what the import saved
    if upload.status != ImportStatus.IMPORTED:
        raise RuntimeError(f"The sample Problems have errors: {upload.report}")
    for kind in (ContentKind.CONCEPTS, ContentKind.PROBLEMS):
        drafts = reviews.list_versions(
            kind,
            status=ContentStatus.DRAFT,
            content_set=CONTENT_SET,
            concept=None,
            after=None,
            limit=100,
        )
        for draft in drafts:
            approve(
                reviews, kind, draft.version.id, seen=draft.version.updated_at, approver=approver
            )


def _make_account(accounts: AccountRepository, key: str, name: str) -> uuid.UUID:
    account_id = accounts.save_google_account(
        google_id=f"playground-{key}", email=f"playground-{key}@example.com", name=name
    )
    if account_id is None:
        raise RuntimeError(f"The playground's {name} is being deleted")
    return account_id


def _zipped_samples() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for file in sorted(SAMPLES.glob("*.yaml")):
            archive.write(file, f"content/{file.name}")
    return buffer.getvalue()
