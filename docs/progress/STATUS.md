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
- GitHub Actions CI: backend lint (incl. ruff S/Bandit), mypy, pytest with a 90% branch-coverage gate, pip-audit;
  frontend oxlint, vitest with a 90% coverage gate, pnpm audit, build; gitleaks secret scan.
- Dependabot for uv, npm and GitHub Actions.
- Claude Code hooks (.claude/settings.json): lint/types after each edit, tests before stopping,
  block edits to committed migrations.

## In flight
- Nothing.

## Next 3
1. Write the first spec (likely the content model: chapters -> concepts -> problems with review states) and stop for review.
2. Database session and repository base class, plus a query-count test helper for N+1 checks.
3. Consent ledger spec (guardian consent check before any student data is processed).

## Known issues
- No layering check yet (import-linter for api -> services -> repositories) and no Playwright e2e in CI;
  add both with the first real feature. Query-count (N+1) test helper comes with the DB session ticket.
- CodeQL is not enabled: on a private repo it needs GitHub Advanced Security (paid). Decide before enabling.
- Arq, KaTeX and the LLM gateway are not installed yet; they arrive with the first ticket that needs them.
- Starlette warns that `httpx` with TestClient is deprecated; harmless for now.
