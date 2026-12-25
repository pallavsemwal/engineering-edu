# STATUS

Read this first in every session. Update it last, in the same PR as the work.

_Last updated: 2026-12-25_

## Current milestone
M1: foundation and accounts. The work is split into 31 tickets, the sub-issues of #7.

## Done
- Repo foundation (PR #1): FastAPI app with GET /health, Alembic set up with no migrations yet, React placeholder,
  Postgres + pgvector and Redis in Docker.
- CI: lint (incl. ruff S/Bandit), strict mypy, 90% branch-coverage gates, dependency audits, gitleaks. Dependabot is on.
- Slash commands and Claude Code hooks.
- Product design agreed: `GLOSSARY.md`, ADR-0002 to ADR-0006, and the parent spec `docs/specs/0000-proveit-backend.md` (#7).
- Agent skills set up in `docs/agents/`.
- First content pack received: Rotational Motion, in `docs/content/`.
- #9: readiness check, first migration, query counter, tests against real Postgres and Redis.
- #10: background jobs, safe logs, standard errors and a one-command Docker stack.
- Content is replaceable, in Content Sets (ADR-0007).
- #11: Google sign-in, profile and date of birth. Not yet tried with a real Google account.
- #19: swappable AI gateway for Gemini and any service that copies OpenAI's format.
- #12: staff roles, their record of changes, and a command that makes the first admin.
- #13: guardian consent, with Mailpit as the test inbox.
- #14: account deletion, which also deletes the data after consent is withdrawn.
- #15: import Concepts and Problems into Content Sets. A converter for the older question bank
  still needs writing. `chapter-data/syllabus-map.yaml` holds its Chapter ID for Rotational Motion.
- #16: approve content, choose the live Content Set, and the public catalogue.
- #17: the approver screen.
- #21: free and Premium access.
- #24: attempt and mark a Problem.
- #25: Hints, the solution lock and Fresh Problems.
- #18: images in Problems. Not yet tried with a real storage service.
- #30: the tutor conversation. Only tried with a stand-in AI.
- #31: the tutor chooses the next step. Only tried with a stand-in AI.
- #32: daily limits on tutor replies.

## In flight
- #33: compare AI models for the tutor. The command is built and in review. No real model has been run yet: that needs API keys and
  costs money. See `backend/evaluation/README.md`. A physics teacher should check its five Problems first.

## Next 3
1. #41: import the older question bank. Needs #18.
2. #26: progress on each Concept. Needs #25.
3. Run the comparison (#33) with real models, then choose one (ADR-0004).

## Build order
1. Foundation: #8 to #10
2. Accounts: #11 to #14
3. Content and the AI gateway: #15 to #20
4. Plans and payments: #21 to #23
5. Learning: #24 to #29
6. Tutor and Lessons: #30 to #35. A small private test with adult students comes after the tutor and progress work.
   The spec for #30 and #31 is approved: `docs/specs/eng-30-tutor-agent.md`.
   Built so far: the conversation, the check that stops answers getting out, choosing the next step, daily limits and the
   command that compares AI models.
7. Notebook Photos and the Visitor sample: #36 and #37

## Content questions, needed before real Problems are prepared and #34
- **Problems: start from the existing bank, then replace it** (ADR-0007). The content pack itself has no Problem files.
  The older project's bank has 44,948 live questions, 797 of them on Rotational Motion and the chapter before it.
  They need our four Hints and Likely Mistakes before students see them. Better content will be regenerated later.
- **What a tolerance means.** Uploads and marking treat 0.01 as 0.01 either side. The first template shared with the content team
  said "within 1%". Confirm before real numerical Problems are approved. `services/content/marking.py` decides it in one place.
- **Guessing.** A student can try until they are right. Should a solve after wrong tries count as an Independent Solve? Ask product
  before #26.
- **Mistakes the tutor notices that aren't listed** are saved in `unlisted_mistakes`. The content team has no screen to read them yet.
- **Pilot size.** The pilot is 3 Chapters and 6 Concepts, but this Chapter alone has 39. Which Concepts are in?
- **No teaching material.** The format has no place for a Concept's main explanation or worked examples. This blocks #34.
- **Unit.** `_concept.yaml` can now have a `unit:` line, and Rotational Motion is in Mechanics. Tell the content team.
- **Codes with underscores** such as `PHY-ROT-TORQUE_LEVER-0001` are accepted. Tell the content team.
- **Missing prerequisites.** 12 prerequisite Concepts belong to Chapters with no files yet. The import will warn, not fail.

## Before any real student joins
- What the tutor does when a student writes about self-harm or abuse, agreed by product and legal. Nothing handles it yet.
- The clean-up job for tutor messages and rough work (see compliance.md)
- AI model chosen by comparing several (ADR-0004), with its cost per student worked out, on a service that runs in India
- Hosting, file storage and email providers chosen and approved. The storage bucket must be private and in India
- Legal and compliance sign-off, owned by the legal team. The retention clean-up job has no ticket until periods are confirmed.
- Verified Razorpay business account, for real payments
- Guardian consent live, with final wording for the notice and email from the legal team (both are drafts in the code)
- Account deletion (#14) live, with an alert if the hourly job stops or fails, and a limit on how long backups are kept

## Known issues
- No layering check yet (import-linter for api -> services -> repositories); add it with the first real feature.
- CodeQL is not enabled: on a private repo it needs GitHub Advanced Security (paid). Decide before enabling.
- **No AI service that runs in India is set up.** Gemini's ordinary API has no region setting, and its free plan lets Google
  use what is sent. Use made-up text only. Vertex AI in an India region would need a new adapter, because it signs in
  differently. A service that copies OpenAI's format and runs in India needs only settings.
- Behind a proxy or load balancer, uvicorn must be told to trust it (`--forwarded-allow-ips`), or every visitor shares
  one sign-in limit. Set this up with hosting.
- `redis` stays on version 5 because `arq` doesn't support newer ones yet.
- Starlette warns that `httpx` with TestClient is deprecated; harmless for now.
- The `triage` and `domain-modelling` skills refer to supporting files that were never copied in.
- The Claude Code hooks call `python3`, which some Windows machines don't have. There, lint-after-edit and the
  committed-migration guard silently do nothing, and the tests-before-stopping hook repeats a failure forever.
- The frontend tools don't start on Node 20.10. CI uses Node 22.
