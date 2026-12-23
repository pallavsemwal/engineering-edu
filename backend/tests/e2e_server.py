"""The real API with made-up staff and content, for the approver screen's end-to-end test.

Run from backend/: uv run python -m tests.e2e_server <file for the credentials>
It needs Postgres and Redis. The database is thrown away when it stops.
"""

import json
import signal
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

import uvicorn
from fastapi.testclient import TestClient

from app.commands.make_admin import main as make_admin
from app.core.config import settings
from app.main import create_app
from tests.content.pack import FOLDER, NUMERIC, NUMERIC_FILE, PACK, import_content
from tests.databases import migrated_database
from tests.google import CLIENT_ID, fake_google
from tests.people import sign_in_person
from tests.pictures import SVG

PORT = 8011
IMAGE = """\
images:
  - {file: lever.svg, alt: A 10 N force on a lever, placement: stem}
answer:
"""
ILLUSTRATED = PACK | {
    NUMERIC_FILE: NUMERIC.replace("answer:\n", IMAGE, 1),
    f"{FOLDER}lever.svg": SVG.decode(),
}


def main(credentials: Path) -> None:
    with (
        migrated_database() as database,
        fake_google() as google,
        tempfile.TemporaryDirectory() as images,
    ):
        settings.storage_folder = images
        settings.database_url = database
        settings.google_client_id = CLIENT_ID
        settings.google_keys_url = google.keys_url
        settings.job_queue = settings.cache_prefix = f"e2e:{uuid.uuid4().hex}"
        people: dict[str, dict[str, Any]] = {
            name: {"name": f"{name} Example", "email": f"{name}@example.com", "sub": name}
            for name in ("admin", "author", "approver", "student")
        }
        with TestClient(create_app(), client=("e2e", 1)) as client:
            staff = {
                name: sign_in_person(client, google, **claims) for name, claims in people.items()
            }
            if make_admin([staff["admin"].id]) != 0:
                raise RuntimeError("Could not make the first admin")
            for role in ("author", "approver"):
                path = f"/v1/staff/{staff[role].id}/roles/{role}"
                staff["admin"].call("PUT", path).raise_for_status()
            report = import_content(staff["author"], ILLUSTRATED)
            if report["status"] != "imported":
                raise RuntimeError(f"The test content was not imported: {report}")
        credentials.parent.mkdir(parents=True, exist_ok=True)
        credentials.write_text(
            json.dumps({name: google.token(**claims) for name, claims in people.items()})
        )
        # Stop as if by Ctrl+C, so the database is still dropped. Running the import job reset this.
        signal.signal(signal.SIGTERM, signal.default_int_handler)
        uvicorn.run(create_app(), port=PORT, log_level="warning")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
