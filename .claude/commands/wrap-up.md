---
description: Finish a session. Updates STATUS and docs, runs checks, drafts the commit.
---
Wrap up the current task.

1. Check that every change has tests (a bug fix has a regression test). Then run the checks
   and fix what fails. Never lower a coverage gate or skip a test to get green:
   - `cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy . && uv run pytest`
   - `cd frontend && pnpm lint && pnpm test:coverage && pnpm build` (if frontend changed)
2. Update `docs/progress/STATUS.md`: done, in flight, next 3, known issues, and the date.
3. If the design changed, update the spec in `docs/specs/` and `docs/architecture.md`.
   If a decision was made, write an ADR with `/new-adr`.
4. Check the diff for PII in logs, migrations that need human review, and unpaginated lists.
5. Show the diff summary and propose small commits with clear messages. Do not push unless asked.
