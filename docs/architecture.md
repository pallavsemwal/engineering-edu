# Architecture

The system map. Keep it short and update it in any PR that changes the shape of the system.
Detailed choices live in docs/adr/.

## Shape today
```
frontend (React/Vite) --HTTP--> backend (FastAPI) --> Postgres 16 + pgvector
                                       |------------> Redis (cache, rate limits, Arq queue)
pipelines/ (offline jobs) -----------------------> Postgres
```
Only `GET /health` exists so far.

## Big ideas
- Students solve problems; every action is recorded as an event.
- Events feed a mastery estimate per concept (simple model first, swappable later).
- Content is organised as chapters -> concepts -> problems, and only reviewed content is shown.
- Background jobs handle anything slow or scheduled.

## Backend layout
```
backend/app/
  api/           routers only: validate input, call a service, shape output
  services/      business logic (mypy strict)
  repositories/  all database access
  core/          settings and shared plumbing
  llm/           the only place that talks to LLM providers
```

## Later (not built yet; each gets an ADR when built)
- Redis cache for approved content; idempotency keys on retried writes.
- Rate limits per student and per IP; LLM tokens and cost logged per request.
- Monthly partitioning of session_events; read replicas.
