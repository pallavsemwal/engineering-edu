# Spec: tutor playground

- Ticket: none yet, asked for by Pallav on 2026-12-25
- Status: in review
- Owner: Pallav
- Last updated: 2026-12-25

## Why
The tutor makes several decisions for each reply, and none of them can be seen. A developer needs to talk to it and see what it
decided, why, and what each AI was told, without a real account or real content.

## What (intuition first)
A page in the staff app, like a chat with the back open. On the left is the Problem, where you can answer and open Hints. In the middle
you talk to the tutor as a made-up student. On the right is how each reply was made:

1. **Decide:** the action chosen, the mistake it suspected, what it was allowed to choose, and whether code had to fall back.
2. **Write and check:** what the AI wrote, and whether the answer check stopped it.

Both show the model, time, tokens, cost, the full instructions and the raw answer.

It uses the same endpoints as students, so what you see is the real tutor. "Load sample Problems" imports three made-up Problems and
approves them, for an empty database. "New student" starts again with a clean history and a full daily limit.

## Out of scope
- Editing instructions or switching models on the page. Models stay in settings.
- Looking at real students' conversations. This is never offered.
- Comparing models: that is #33.

## API
Only when `PROVEIT_ENV` is `local`, and not in the API docs.

| Endpoint | What it does |
| --- | --- |
| `POST /dev/tutor/students` | Makes an adult student with consent and Premium. Gives a session token, and which models are set up |
| `POST /dev/tutor/samples` | Loads and approves the sample Problems. Safe to repeat |
| `GET /dev/tutor/attempts/{id}/records` | How each reply in your own Attempt was made, oldest first |

## Data
No tables. The app keeps the latest 200 records in memory, and they are gone when it restarts.

## Compliance
- Records hold conversations, so they are never logged or saved, and are not kept at all outside `local`.
- A student can only read the records of their own Attempts.
- The page is left out of production builds.

## Acceptance criteria
- [ ] From an empty database, a developer can talk to the tutor without signing in
- [ ] Every reply shows its decision, both AI requests and what the answer check did
- [ ] Nothing about it exists when the environment isn't `local`
