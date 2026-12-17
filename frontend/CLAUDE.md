# frontend/ — local conventions

This is the internal approver screen only. Student and guardian screens are built elsewhere.

- Use pnpm. Run: `pnpm dev`. Check: `pnpm lint && pnpm test:coverage && pnpm build` (90% coverage gate).
- TypeScript strict; no `any` without a comment saying why.
- Maths is rendered with KaTeX (added with the first feature that needs it). Typed maths only.
- English only for now; keep user-facing strings together so they are easy to find later.
- Never put PII in URLs, local storage or console logs.
