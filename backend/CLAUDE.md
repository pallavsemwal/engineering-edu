# backend/ — local conventions

Run everything from `backend/` with uv. Never `pip install`.

- Run: `uv run uvicorn app.main:app --reload`
- Check: `uv run ruff check . && uv run ruff format --check . && uv run mypy . && uv run pytest` (90% branch coverage gate)
- Settings come from `app/core/config.py` (env prefix `PROVEIT_`). No secrets in code.
- Layering: `app/api/` routers call `app/services/`, which call `app/repositories/`.
  Routers never touch the session or run SQL. Tables are in `app/models/`.
- Every new table model must be imported in `alembic/env.py` so autogenerate sees it, and listed in
  `app/services/deletion.py` as deleted with the account or kept.
- Content: `app/services/content/`. `format.py` is the only format the app knows. A new source is one converter in `sources.py`.
- Files: `app/core/storage.py`. Give `links_to` only the images this person may see. For a student who has had no help, that is
  `question_images` from `app/services/content/images.py`.
- Cache: `CacheDep` from `app/core/cache.py`, for public data only. Call `forget` after committing a change to it.
- Migrations: autogenerate, then read and fix by hand. Never edit one that has been applied.
- Logs: `structlog.get_logger(__name__)`. Log IDs, names of things and numbers, never what a person typed, request
  bodies, real addresses, headers or exception messages. `app/core/logs.py` enforces most of this.
- Signed-in endpoints take `SignedIn` from `app/api/signed_in.py`, and only ever use that account's own data.
- Personal student endpoints go under `/v1/student/` and take `ActiveStudent` from `app/api/student_access.py`, which
  checks consent. A test finds every endpoint and fails if one has no check.
- Anything that uses a Concept takes `UsableConcept` from `app/api/plan_access.py`, which also checks Free and Premium.
- Attempts: `app/services/attempts.py`. Record every student action with `_record`, without what they wrote. No response may hold
  an answer key.
- Email: `app/core/email.py`, only from a job. Queue jobs with `QueueDep`. Scheduled jobs go in `SCHEDULED`.
- Staff endpoints go under `/v1/staff` on a router with `needs_role(...)` from `app/api/staff_access.py`. A test finds
  every one and checks that students are refused.
- Database: repositories get the request's session. Services call `commit()`; anything else is undone.
- Errors: raise `HTTPException` with a message that is safe to show. Every error leaves as code, message and request ID.
- Jobs: write an async function, then add `job(function)` to `JOBS` in `app/jobs/__main__.py`. Jobs can run up to
  3 times, so running one again must be safe. Pass IDs as arguments, not personal data.
- AI: `async with open_gateway() as gateway: await gateway.ask("tutor", messages, instructions=...)`. Handle `LLMError`.
  For text as it is written: `async with gateway.stream(...) as reply: async for piece in reply`, then `reply.finished`.
  Only `app/llm/` may talk to a provider, and a test checks this. Keep PII out of prompts. Tests always get the
  stand-in model. To add a provider, see the top of `app/llm/providers.py`.
- To see why the tutor replied as it did: the tutor playground, in `frontend/README.md`. `app/services/playground/` records it, only in local.
- Tests live in `tests/`, mirroring `app/`. Endpoints get API tests; services get unit tests.
