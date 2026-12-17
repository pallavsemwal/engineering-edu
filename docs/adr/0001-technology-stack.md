# ADR-0001: Technology stack

- Status: Accepted (default LLM model superseded by ADR-0004)
- Date: 2026-12-16
- Deciders: Tech team

## Context
ProveIt is adaptive JEE prep for Indian students, mostly minors. We need to serve lakhs of
students on cheap infrastructure, keep all personal data in India (DPDP), and move fast with a
small backend team. LLM calls are the main running cost.

## Decision
- Backend: Python 3.12, uv, FastAPI, SQLModel, Alembic, Arq on Redis for background jobs, pytest.
- Frontend: React + TypeScript + Vite, KaTeX for typed maths.
- Data: Postgres 16 with pgvector; Redis for cache, rate limits and the job queue.
- Offline work (IRT calibration, content import) lives in `pipelines/`, separate from the API.
- LLM: all calls go through one gateway in `backend/app/llm/`. Default model gemini-2.5-flash.
- Hosting: an India region for anything holding PII. Local dev via docker-compose.

## Alternatives considered
- Django: batteries included, but heavier and less natural for an async, API-only service.
- Celery: more features than we need; Arq is small, async-native and uses the Redis we already run.
- A separate vector database: unnecessary at our scale while pgvector lives in the same Postgres.
- Calling LLM providers directly from features: no single place for cost logging, caps, PII
  scrubbing or provider swaps.

## Consequences
- Python lets the API and the psychometrics pipelines share models and code.
- One Postgres and one Redis keep infrastructure cheap; partitioning and read replicas come later.
- The LLM gateway is a hard rule: per-request token and cost logging and the tutor cap live there.
