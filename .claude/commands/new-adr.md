---
description: Record a decision as a new numbered ADR.
argument-hint: <decision title>
---
Record an ADR for: $ARGUMENTS

1. Find the highest number in `docs/adr/` and use the next one, zero-padded to 4 digits.
2. Copy `docs/adr/_template.md` to `docs/adr/NNNN-short-title.md` and fill it in:
   context, decision, alternatives considered, consequences. Keep it under a page.
3. If it replaces an earlier ADR, set that one's status to "Superseded by ADR-NNNN"
   (change only the status line).
4. Add the new ADR to the table in `docs/adr/README.md`.
