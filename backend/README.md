# ProveIt backend

FastAPI + SQLModel + Alembic. Read the root `CLAUDE.md` and `backend/CLAUDE.md` first.

```bash
docker compose -f ../infra/docker-compose.yml up -d --wait postgres redis   # tests need these
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload   # http://localhost:8000/health
uv run python -m app.jobs              # background worker, in a second terminal
uv run python -m app.commands.make_admin you@example.com   # after you have signed in once
uv run python -m app.commands.compare_models show   # compare AI models: see evaluation/README.md
uv run pytest
uv run ruff check . && uv run mypy .
```
