# Spec: Finish the project setup

- Ticket: #9 and #10
- Status: built
- Owner: Tech team
- Last updated: 2026-12-17

## Why
The repo already has the app skeleton, Docker services and CI checks. Features also need a database layer, background
jobs, safe logs, and tests that run against real services.

## What

**#9: Database access and real-service tests**
- Only repositories talk to the database. Each request getting its own session moves to #11, the first ticket that stores anything.
- Tests run against real Postgres and Redis, locally and in CI.
- A test helper checks how many queries ran, to catch N+1 problems.
- CI applies all migrations to an empty database and checks that the models match.

**#10: Background jobs, safe logs and errors**
- Docker Compose also runs the API and an Arq worker. One small example job proves that the worker runs.
- Logs are JSON with a request ID. They never hold request bodies, query strings, cookies or auth headers.
- Errors share one shape: code, message and request ID, with no internal details. The request ID is also in the `X-Request-ID` header.
- Jobs are tried up to 3 times, with a time limit.
- Outside local development, the app refuses to start if a required setting is missing.

## Out of scope
Sign-in, accounts, content, AI calls, payments, photo storage, email and hosting.

## API
| Endpoint | Returns |
|----------|---------|
| `GET /health` | 200 while the app runs. Exists already and touches no service |
| `GET /health/ready` | 200 if Postgres and Redis answer, otherwise 503 naming each one that failed |

Product endpoints will start with `/v1`.

Ready: `{"status": "ok", "checks": {"postgres": "ok", "redis": "ok"}}`

Not ready: `{"status": "unavailable", "checks": {"postgres": "failed", "redis": "ok"}}`

## Data
No product tables. The first migration enables the `vector` extension, so that databases created outside Docker have it too.

## Compliance
No personal data is stored. The log rules above are tested.

## Scale
The readiness check gives up on a service after 2 seconds, so a hung database can't hang the check.

## Dependencies
- #9: `redis`
- #10: `arq` and `structlog`

## Tests
Through the HTTP API with real Postgres and Redis. "Down" means a port where nothing is listening, not a mock.

## Acceptance criteria
Listed in #9 and #10.
