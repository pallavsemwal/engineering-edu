# Compliance (DPDP Act, India)

Our users are mostly minors. For students under 18, a guardian consents and pays. Adult students do both themselves. These rules are not optional;
a PR that breaks one is not merged. When in doubt, ask before building.

## Data residency
- All personal data is stored and processed in India. No service outside India receives PII.
- Third-party services (LLMs, email, analytics) get no PII unless they process it in India and
  the task needs it.

## Consent
- Before processing data of a student under 18, check for active guardian consent in the consent ledger.
- Adult students give their own consent, recorded in the same ledger.
- The ledger is append-only: grants and withdrawals are events with timestamps. The database refuses edits and deletes.
- A Guardian's approval stops counting when the student turns 18. The student must then agree for themselves.
- Withdrawing is final. The student would have to start again with a new account.
- Withdrawal or account deletion stops access immediately. Data is deleted within 7 days, except records the law requires, such as payments.
- An hourly job deletes accounts after a wait, set by `PROVEIT_DELETION_WAIT_DAYS` (6 days, and never more). It can't be undone.
- `app/services/deletion.py` lists every table as deleted or kept. Kept records hold account IDs only, never names or addresses.
- A Guardian must withdraw consent for their current students before deleting their own account.

## What we never do
- Profiling for ads, behavioural tracking for marketing, biometrics.
- Selling or sharing personal data.

## Minimising data
- No PII in logs, traces, error messages or LLM prompts beyond what the task needs.
- Use opaque IDs in logs. Never log request bodies that may hold student input.
- LangGraph can send whole conversations to LangSmith, outside India, if an environment variable is set. Code switches this off
  whatever the environment says, and a test proves it.
- A mistake the content team hasn't listed is kept as the AI's short description, with the Problem, Concept and day, and nothing
  that says whose it was. It stays after an account is deleted. A description that repeats the student's words, or has their name,
  an email address or a phone number, is dropped. This can't catch everything, such as a friend's name.
- The tutor's AI gets no name, email or ID. A student can still type personal details, so its model must run in India.

## Retention
| Data | Rule |
|------|------|
| Rough work | Deleted 90 days after last edit |
| Tutor messages | Deleted after 90 days. The job is **not built yet**: it needs the confirmed period, and must run before real students join |
| Unfinished problems | Read-only after 30 days of inactivity (`PROVEIT_ATTEMPT_OPEN_DAYS`). Checked on each request, so no job runs |

Retention is enforced by scheduled jobs, not by hand. Periods are settings, and the legal team confirms them before real students join.
Visitor chats are deleted within 24 hours.
A Guardian's emailed address is cleared when the link is used or replaced, or within an hour of expiring.

## Guardian visibility
Guardians see only the Overview: rough overall and chapter progress. Never transcripts, photos, rough work or mistakes.
Adult students have no guardian view.

## Checklist for every spec
- [ ] Does this touch a student's data? Where is the consent check?
- [ ] Where is the data stored, and is it in India?
- [ ] Can any PII reach logs, traces, errors or an LLM prompt?
- [ ] What is the retention rule, and which job enforces it?
- [ ] Is it deleted with the account? List new tables in `app/services/deletion.py`.
- [ ] What can a guardian see?
