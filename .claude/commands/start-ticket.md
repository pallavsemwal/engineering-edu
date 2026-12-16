---
description: Start a ticket. Reads STATUS, the spec and ADRs, then proposes a plan.
argument-hint: ENG-xx [short-name]
---
Start work on ticket $ARGUMENTS.

1. Read `docs/progress/STATUS.md`.
2. Find the spec for this ticket in `docs/specs/`. If there is none, stop and offer to write
   one with `/new-spec`. Do not write code without an approved spec.
3. Read the ADRs in `docs/adr/` that touch this area, and `docs/compliance.md` if the ticket
   touches student or guardian data.
4. Create a branch named `eng-xx-short-name` from the latest main.
5. Write a short plan: files to change, tests to add, migrations (if any), compliance checks,
   and open questions. Product questions are listed, not answered by guessing.
6. Wait for the plan to be approved before writing code.
