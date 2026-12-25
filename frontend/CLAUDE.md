# frontend/ — local conventions

This is the internal approver screen, plus the tutor playground for developers, which production builds leave out. Student and guardian screens are built elsewhere.

- Use pnpm. Run: `pnpm dev`. Check: `pnpm lint && pnpm test:coverage && pnpm build` (90% coverage gate).
- End to end: `pnpm exec playwright test`. It starts the real backend with made-up staff and content, and needs Postgres
  and Redis from `infra/docker-compose.yml`. Run `pnpm exec playwright install chromium` once.
- Tests use the screen as staff do, through `App`. `src/test/backend.ts` stands in for the backend: keep it true to the API.
- TypeScript strict; no `any` without a comment saying why.
- Maths is rendered with KaTeX, through `Maths.tsx`. Typed maths only.
- English only for now; keep user-facing strings together so they are easy to find later.
- Never put PII in URLs, local storage or console logs.
