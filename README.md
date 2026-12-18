# ProveIt

Adaptive, DPDP-compliant JEE prep for Indian students.

Start with [CLAUDE.md](CLAUDE.md) and [docs/progress/STATUS.md](docs/progress/STATUS.md).

| Folder | What |
|--------|------|
| `backend/` | FastAPI API (Python 3.12, uv) |
| `frontend/` | Internal approver screen (React + TypeScript + Vite) |
| `pipelines/` | Offline jobs (IRT calibration, content import) |
| `infra/` | docker-compose for the API, worker, Postgres and Redis |
| `docs/` | Specs, ADRs, architecture, compliance, status |

Building a frontend? Read [docs/frontend-guide.md](docs/frontend-guide.md).

```bash
# Everything in Docker: API on http://localhost:8000/docs, worker, Postgres and Redis
docker compose -f infra/docker-compose.yml up --build

# Or work on the backend directly (see backend/README.md)
docker compose -f infra/docker-compose.yml up -d --wait postgres redis

# Approver screen
cd frontend && pnpm install && pnpm dev
```
