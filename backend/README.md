# ProveIt backend

FastAPI + SQLModel + Alembic. Read the root `CLAUDE.md` and `backend/CLAUDE.md` first.

```bash
uv sync
uv run uvicorn app.main:app --reload   # http://localhost:8000/health
uv run pytest
uv run ruff check . && uv run mypy .
```
