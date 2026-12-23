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

To sign in, use the same Google client ID as the backend (`PROVEIT_GOOGLE_CLIENT_ID`), with `http://localhost` and
`http://localhost:5173` as authorised JavaScript origins. You also need the `approver` or `author` role, which an admin gives.
