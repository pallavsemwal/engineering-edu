# ProveIt frontend

React + TypeScript + Vite. Read the root `CLAUDE.md` and `frontend/CLAUDE.md` first.

The internal approver screen. Staff sign in, read drafts with their maths shown properly, and edit, approve or reject them.

```bash
cp .env.example .env.local   # then add the Google client ID
pnpm install
pnpm dev     # http://localhost:5173, needs the backend running
pnpm test
pnpm lint
pnpm build   # type-checks, then bundles
```

`pnpm dev` passes API calls to `http://localhost:8000`. Set `PROVEIT_API_URL` to use another address.

## Tutor playground
Talk to the tutor as a made-up student and see how each reply was made. It needs no Google account.

1. Start the backend with `PROVEIT_ENV=local`, for example with `docker compose -f infra/docker-compose.yml up --build`.
2. Run `pnpm dev`, open http://localhost:5173 and choose "Open the tutor playground".
3. Choose "Load sample Problems" if there are none yet, then open one.

Without an AI model it gives a fixed stand-in answer. To use a real one, set `PROVEIT_LLM_TUTOR_DECIDE__...`,
`PROVEIT_LLM_TUTOR__...` and a key in `backend/.env`, as `backend/.env.example` shows. For Docker, also put `PROVEIT_ENV_FILE=.env` in
`infra/.env`. Use made-up text only.

## Signing in
To sign in, use the same Google client ID as the backend (`PROVEIT_GOOGLE_CLIENT_ID`), with `http://localhost` and
`http://localhost:5173` as authorised JavaScript origins. You also need the `approver` or `author` role, which an admin gives.
