# ProveIt — CLAUDE.md

Adaptive, DPDP-compliant JEE prep for Indian students (mostly minors).
For students under 18, a guardian consents and pays; adult students do both themselves. The goal is to serve lakhs of students on cheap infrastructure. The first release is sized for 2,000 to 3,000.
This repo is backend only, plus one internal screen for approving content. Student and guardian screens are built elsewhere against our API.

## Before you start any task
1. Read docs/progress/STATUS.md (what's current, what's next).
2. Read the ticket and the parent spec (docs/specs/0000-proveit-backend.md). A ticket counts as its own spec unless it says "Spec first": then write the spec in docs/specs/ and stop for review.
3. Check docs/adr/ before reversing any decision. A new decision gets a new ADR.

## When you finish any task
1. Update STATUS.md (done, in flight, next 3, known issues).
2. Update the spec and docs/architecture.md if the design changed.
3. Make tests, lint and types pass. Use small commits with clear messages.

## Stack
- backend/: Python 3.12, uv, FastAPI, SQLModel, Alembic, Arq + Redis, pytest
- frontend/: the internal approver screen, and a tutor playground for developers. React + TypeScript + Vite, KaTeX for maths
- pipelines/: offline jobs (nightly IRT calibration, content import)
- infra/: docker-compose (Postgres 16 + pgvector, Redis); prod in an India region
- Tutor: LangGraph (ADR-0002). Its model calls go through the LLM gateway.
- LLM: one gateway in backend/app/llm/. Never call providers directly. The model is not decided: provider, model and region are settings, chosen per job (ADR-0004).
- Payments: Razorpay hosted checkout, one-time passes (ADR-0003)

## Commands
- Run everything: `docker compose -f infra/docker-compose.yml up`
- Backend tests: `cd backend && uv run pytest`
- Lint and types: `uv run ruff check . && uv run mypy .`
- Migrations: `uv run alembic revision --autogenerate -m "..."` then review by hand
- Frontend: `cd frontend && pnpm dev` / `pnpm test` / `pnpm lint`

## Architecture (high level; detail grows in docs/architecture.md)
- Students solve problems; every action is recorded as an event.
- Events feed a mastery estimate per concept (simple model first, swappable later).
- Content is organised as subjects -> units -> chapters -> concepts -> problems, and only approved content is shown.
- Content is replaceable (ADR-0007): everything belongs to a Content Set, one set is live per concept, and progress attaches to stable concept codes, never to a set.
- The tutor may reword approved hints and suggest an unlisted mistake as a question. It never invents physics facts or problems.
- Background jobs handle anything slow or scheduled.

## Non-negotiables (compliance)
- All personal data stays in India. No services outside India for PII.
- Most students are minors: for under-18s, check active guardian consent in the consent ledger before processing their data. Adults consent for themselves.
- No profiling for ads, no biometrics, no selling or sharing data.
- No PII in logs, traces, error messages or LLM prompts beyond what the task needs.
- Retention: rough work 90 days after last edit; tutor messages 90 days; problems read-only after 30 days of inactivity. Keep periods configurable: legal will confirm them before real students join.
- Account deletion or withdrawn consent: access stops immediately, data is deleted within 7 days, except payment records the law requires.
- Guardians see only the Overview (rough overall and chapter progress). No transcripts, photos, rough work or mistakes.

## Product rules engineering must enforce
- Assisted solves never earn mastery. Track learning activity and independent mastery separately.
- Tutor cap, in live AI replies: premium 60 a day (notice at 50), free 15 a day, both reset at midnight IST. Visitors 5 per 24 hours, plus a total daily budget. All configurable.
- The answer key does the marking, never the AI. Multiple-correct needs the exact set.
- The full solution stays locked until every hint is used and the student has tried once more. The agent does not receive the answer before then.
- English only (for now). Maths is typed. Notebook photos (10 per student per day) are saved privately but not read by AI yet.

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
- Tests first, one ticket at a time: write the ticket's failing tests, stop for review, then write the code.
  If a test turns out to be wrong, say so and explain before changing it.
- One ticket per session and branch (`eng-xx-short-name`, where xx is the GitHub issue number). Keep PRs small.
- Ask before adding a dependency, a new service or anything that costs money.
- When unsure about product behaviour, stop and ask. Don't invent it.

## Docs map
- docs/progress/STATUS.md — current state (read first)
- docs/specs/ — one spec per feature
- docs/adr/ — numbered decision records
- docs/architecture.md — system map
- docs/frontend-guide.md — how a frontend uses the API. Update it in any PR that changes an endpoint
- docs/compliance.md — DPDP rules in detail
- .claude/commands/ — /start-ticket, /wrap-up, /new-spec, /new-adr
- docs/content/ — content packs and the content format guide
- GLOSSARY.md — domain terms; use them in code, tests and issues

## Agent skills

### Issue tracker

Issues live in GitHub Issues (`pallavsemwal/engineering-edu`), via the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default triage labels, each named after its role. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
