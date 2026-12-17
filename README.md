# ProveIt

Adaptive, DPDP-compliant JEE prep for Indian students.

Start with [CLAUDE.md](CLAUDE.md) and [docs/progress/STATUS.md](docs/progress/STATUS.md).

| Folder | What |
|--------|------|
| `backend/` | FastAPI API (Python 3.12, uv) |
| `frontend/` | Internal approver screen (React + TypeScript + Vite) |
| `pipelines/` | Offline jobs (IRT calibration, content import) |
| `infra/` | docker-compose for local Postgres + Redis |
| `docs/` | Specs, ADRs, architecture, compliance, status |

```bash
docker compose -f infra/docker-compose.yml up -d
cd backend && uv sync && uv run uvicorn app.main:app --reload
cd frontend && pnpm install && pnpm dev
```
