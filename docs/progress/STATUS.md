# STATUS

Read this first in every session. Update it last, in the same PR as the work.

_Last updated: 2026-12-16_

## Current milestone
M0: repo foundation. Skeleton, docs-as-memory and CI, no product features yet.

## Done
- Root CLAUDE.md, module CLAUDE.md files (backend, frontend, pipelines).
- Docs skeleton: STATUS, specs/, adr/ (template + ADR-0001 stack), architecture.md, compliance.md.
- Slash commands: /start-ticket, /wrap-up, /new-spec, /new-adr.
- backend/: uv project, FastAPI app with GET /health and a test, ruff, mypy (strict), Alembic initialised (no migrations yet).
- frontend/: Vite + React + TS placeholder page, oxlint, vitest smoke test.
- infra/docker-compose.yml: Postgres 16 + pgvector, Redis 7.
- GitHub Actions CI: backend lint, types, tests; frontend lint, tests, build.

## In flight
- Nothing.

## Next 3
1. Write the first spec (likely the content model: chapters -> concepts -> problems with review states) and stop for review.
2. Database session and repository base class, plus a query-count test helper for N+1 checks.
3. Consent ledger spec (guardian consent check before any student data is processed).

## Known issues
- No Claude Code hooks yet (ruff/mypy after edits, migration review guard). Planned as a follow-up.
- Arq, KaTeX and the LLM gateway are not installed yet; they arrive with the first ticket that needs them.
- Starlette warns that `httpx` with TestClient is deprecated; harmless for now.
