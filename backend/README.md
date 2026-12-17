# ProveIt backend

FastAPI + SQLModel + Alembic. Read the root `CLAUDE.md` and `backend/CLAUDE.md` first.

```bash
docker compose -f ../infra/docker-compose.yml up -d --wait   # tests need Postgres and Redis
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload   # http://localhost:8000/health
uv run pytest
uv run ruff check . && uv run mypy .
```
