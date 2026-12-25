# Architecture

The system map. Keep it short and update it in any PR that changes the shape of the system.
Detailed choices live in docs/adr/.

## Shape today
```
approver screen (frontend/) ----------HTTP--> backend (FastAPI) --> Postgres 16 + pgvector
student and guardian screens (elsewhere) --------^      |---------> Redis (cache, rate limits, Arq queue)
pipelines/ (offline jobs) -----------------------> Postgres
```
The same image also runs a background worker (`python -m app.jobs`), which takes jobs from the Arq queue in Redis.
People sign in with Google. The app checks Google's token itself, then gives out its own session token, stored only as a
hash. A date of birth can be set once and decides whether a Guardian must consent.
Consent is a logbook that can only be added to. One shared check reads it on every personal student request. Emails go out
through the worker, over ordinary SMTP.
Deleting an account, or withdrawing consent, stops access at once and marks the account. An hourly job deletes it within
7 days, and Postgres deletes every row that belongs to it. Consent events and staff role changes stay, with account IDs only.
Staff have roles (author, Approver, admin), checked on every request, and every change is recorded.
Authors upload content as a zip. A background job checks every file and saves all of it as drafts, or nothing. Concept codes
are shared, and what a Concept says and its Problems belong to a Content Set (ADR-0007). See `docs/content/importing.md`.
Images are checked with the content and kept in private file storage: a folder in development, or any service that speaks Amazon
S3's format elsewhere (ADR-0009). They are stored under a fingerprint of their contents, so a changed image never replaces the one an
approved version uses. People open them through links that last a few minutes. A student gets links to the images in the
question and options, and to the others only once that Hint or the solution is unlocked.
Approvers approve drafts and choose the live Content Set for each Concept, and both are recorded. The public catalogue shows
only live, approved content, without questions or answers. It is cached in Redis until the next approval or switch.
The approver screen in `frontend/` does this in a browser. It calls the same staff endpoints as anyone else, and keeps its
session token only in memory, so reloading the page means signing in again.
Every Concept needs Premium unless an Approver makes it free. An admin can give a student Premium until a date. One shared check
(`app/api/plan_access.py`) reads both on every request that uses a Concept, so Premium ends by itself.
A student's work on a Problem is an Attempt. It keeps the Problem version it started with, and `services/content/marking.py` marks
answers against the answer key. Every action is added to `session_events`, without the student's working.
The rules about help are together in `services/attempt_rules.py`: when the solution opens, what makes a solve assisted, and when a
Fresh Problem is offered. `AttemptRepository.list_unseen` finds them: never opened, closest difficulty first.
Each Attempt can have one tutor conversation, kept in our own tables (ADR-0008). `services/tutor/` holds it, and is the only place
that uses LangGraph. For each message, `graph.py` asks one AI what helps next, carries it out, then asks another AI to
write the reply. `choice.py` holds what the first AI may choose and refuses anything else. `briefing.py` decides what each AI is told,
and `answer_check.py` stops a sentence that gives the answer away. `desk.py` writes in the background, so a reply is finished and saved even if the student leaves. No
database connection is held while an AI works. Mistakes that aren't listed yet go to `unlisted_mistakes`, with no link to a student.
`allowance.py` works out how many replies a student has left today from their saved turns (ADR-0010). Its rules are settings.
Health endpoints: `GET /health` (the app is running) and `GET /health/ready` (Postgres and Redis answer).

## Big ideas
- Students solve problems; every action is recorded as an event.
- Events feed a mastery estimate per concept (simple model first, swappable later).
- Content is organised as subjects -> units -> chapters -> concepts -> problems, and only approved content is shown.
- The tutor is an agent built with LangGraph (ADR-0002). Code, not the agent, enforces marking, the solution lock and daily limits.
- AI models are swappable behind one gateway (ADR-0004), and so is the mastery model (ADR-0006).
  Every AI request is recorded in `llm_requests` with its model, tokens, cost and time, but not its text or who it was for.
- Background jobs handle anything slow or scheduled.

## Backend layout
```
backend/app/
  api/           routers only: validate input, call a service, shape output
  services/      business logic (mypy strict)
  repositories/  all database access
  models/        database tables
  core/          settings and shared plumbing
  jobs/          background jobs, with shared retries, time limits and logs
  llm/           the only place that talks to LLM providers
```

## Later (not built yet; each gets an ADR when built)
- Rate limits per student and per IP; LLM tokens and cost logged per request.
- Monthly partitioning of session_events; read replicas.

## Trying the tutor by hand
On a developer's machine the tutor's desk also records how it makes each reply, in memory only. The tutor playground in the staff app
shows the records. Elsewhere, neither the recording nor its endpoints exist. See [the spec](specs/tutor-playground.md).
