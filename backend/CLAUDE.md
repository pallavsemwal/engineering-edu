# backend/ — local conventions

Run everything from `backend/` with uv. Never `pip install`.

- Run: `uv run uvicorn app.main:app --reload`
- Check: `uv run ruff check . && uv run ruff format --check . && uv run mypy . && uv run pytest` (90% branch coverage gate)
- Settings come from `app/core/config.py` (env prefix `PROVEIT_`). No secrets in code.
- Layering: `app/api/` routers call `app/services/`, which call `app/repositories/`.
  Routers never touch the session or run SQL.
- Every new table model must be imported in `alembic/env.py` so autogenerate sees it.
- Migrations: autogenerate, then read and fix by hand. Never edit one that has been applied.
- LLM calls only through `app/llm/`. Log tokens and cost there; keep PII out of prompts.
- Tests live in `tests/`, mirroring `app/`. Endpoints get API tests; services get unit tests.
