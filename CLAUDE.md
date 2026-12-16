# ProveIt — CLAUDE.md

Adaptive, DPDP-compliant JEE prep for Indian students (mostly minors).
A guardian pays and consents. The goal is to serve lakhs of students on cheap infrastructure.

## Before you start any task
1. Read docs/progress/STATUS.md (what's current, what's next).
2. Read the spec in docs/specs/ for the task. If there is none, write it first and stop for review.
3. Check docs/adr/ before reversing any decision. A new decision gets a new ADR.

## When you finish any task
1. Update STATUS.md (done, in flight, next 3, known issues).
2. Update the spec and docs/architecture.md if the design changed.
3. Make tests, lint and types pass. Use small commits with clear messages.

## Stack
- backend/: Python 3.12, uv, FastAPI, SQLModel, Alembic, Arq + Redis, pytest
- frontend/: React + TypeScript + Vite, KaTeX for maths
- pipelines/: offline jobs (nightly IRT calibration, content import)
- infra/: docker-compose (Postgres 16 + pgvector, Redis); prod in an India region
- LLM: one gateway in backend/app/llm/. Default gemini-2.5-flash. Never call providers directly.

## Commands
- Run everything: `docker compose -f infra/docker-compose.yml up`
- Backend tests: `cd backend && uv run pytest`
- Lint and types: `uv run ruff check . && uv run mypy .`
- Migrations: `uv run alembic revision --autogenerate -m "..."` then review by hand
- Frontend: `cd frontend && pnpm dev` / `pnpm test` / `pnpm lint`

## Architecture (high level; detail grows in docs/architecture.md)
- Students solve problems; every action is recorded as an event.
- Events feed a mastery estimate per concept (simple model first, swappable later).
- Content is organised as chapters -> concepts -> problems, and only reviewed content is shown.
- Background jobs handle anything slow or scheduled.

## Non-negotiables (compliance)
- All personal data stays in India. No services outside India for PII.
- Students are minors: check active guardian consent in the consent ledger before processing their data.
- No profiling for ads, no biometrics, no selling or sharing data.
- No PII in logs, traces, error messages or LLM prompts beyond what the task needs.
- Retention: rough work 90 days after last edit; tutor messages 90 days; problems read-only after 30 days of inactivity.
- Guardians see aggregate and chapter progress only. No transcripts, rough work or mistakes.

## Product rules engineering must enforce
- Assisted solves never earn mastery. Track learning activity and independent mastery separately.
- Tutor cap: 60 live replies per student per day, notice at 50, reset at midnight IST.
- Typed maths only. English only (for now).

## Scale rules (design for 1 lakh+ concurrent-ish users)
- Stateless API; all state in Postgres or Redis. Anything over 300 ms goes to an Arq job.
- Every list endpoint is paginated. No unbounded queries. Watch for N+1 (query-count tests).
- Plan for monthly partitioning of session_events and other high-volume tables.

## Code conventions
- Layering: api/ (routers) -> services/ (logic) -> repositories/ (DB). No DB calls in routers.
- Pydantic or SQLModel schemas at every boundary. Type hints everywhere; mypy strict in services.
- Migrations are reviewed by a human. Never edit an applied migration.
- Feature flags for anything experimental.
- Tests: unit tests for services, API tests for endpoints, one happy path plus edge cases.

## Quality and security gates (CI blocks the merge if any fail)
- Every change ships with tests. A bug fix starts with a failing test that reproduces it.
- Coverage: 90% branch coverage, backend and frontend. Never lower the gate to get green.
- Never skip, xfail or delete a test to get green. Fix the code or ask.
- Security: ruff `S` (Bandit) rules, pip-audit, pnpm audit, gitleaks. No secrets in code; use env vars.
- Validate all input at the boundary; parameterised queries only; authz check on every student-data endpoint.
- Hooks in .claude/settings.json lint after each edit, run tests before you stop, and block edits to committed migrations.
- Full local check: `cd backend && uv run ruff check . && uv run mypy . && uv run pytest`;
  `cd frontend && pnpm lint && pnpm test:coverage && pnpm build`.

## Working style
- Spec first, then code. Intuition before maths in docs.
- One ticket per session and branch (`eng-xx-short-name`). Keep PRs small.
- Ask before adding a dependency, a new service or anything that costs money.
- When unsure about product behaviour, stop and ask. Don't invent it.

## Docs map
- docs/progress/STATUS.md — current state (read first)
- docs/specs/ — one spec per feature
- docs/adr/ — numbered decision records
- docs/architecture.md — system map
- docs/compliance.md — DPDP rules in detail
- .claude/commands/ — /start-ticket, /wrap-up, /new-spec, /new-adr