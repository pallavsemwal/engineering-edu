"""Make someone an admin: python -m app.commands.make_admin their-email@example.com

Creates the first admin, or a new one if nobody can sign in as admin any more. It needs access to
the server, so there is no open endpoint for this. The person must have signed in once.
"""

import argparse
import sys
import uuid

from sqlalchemy import create_engine
from sqlmodel import Session

from app.core.config import settings
from app.models.staff import Role
from app.repositories.staff import StaffRepository
from app.services.staff import AccountNotFound, find_by_email, give_role


def main(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.commands.make_admin")
    parser.add_argument("person", help="their email address, or their account ID")
    person = parser.parse_args(arguments).person
    engine = create_engine(settings.database_url)
    try:
        with Session(engine) as session:
            return _make_admin(StaffRepository(session), person)
    finally:
        engine.dispose()


def _make_admin(staff: StaffRepository, person: str) -> int:
    ids = _find(staff, person)
    if not ids:
        print("No account found. Ask them to sign in once, then run this again.")
        return 1
    if len(ids) > 1:
        print("Several accounts use this address, newest first. Run this again with one ID:")
        print("\n".join(str(account_id) for account_id in ids))
        return 1
    try:
        give_role(staff, ids[0], Role.ADMIN, changed_by=None)
    except AccountNotFound:
        print("This account is being deleted, so it can't be an admin.")
        return 1
    print("Done. They are an admin.")
    return 0


def _find(staff: StaffRepository, person: str) -> list[uuid.UUID]:
    try:
        account = staff.get_account(uuid.UUID(person))
    except ValueError:
        return [member.account.id for member in find_by_email(staff, person)]
    return [account.id] if account else []


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
