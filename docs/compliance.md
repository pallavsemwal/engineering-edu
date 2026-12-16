# Compliance (DPDP Act, India)

Our users are mostly minors. A guardian pays and consents. These rules are not optional;
a PR that breaks one is not merged. When in doubt, ask before building.

## Data residency
- All personal data is stored and processed in India. No service outside India receives PII.
- Third-party services (LLMs, email, analytics) get no PII unless they process it in India and
  the task needs it.

## Consent
- Before processing a student's data, check for active guardian consent in the consent ledger.
- The ledger is append-only: grants and withdrawals are events with timestamps.
- Withdrawal stops processing; deletion follows the retention rules below.

## What we never do
- Profiling for ads, behavioural tracking for marketing, biometrics.
- Selling or sharing personal data.

## Minimising data
- No PII in logs, traces, error messages or LLM prompts beyond what the task needs.
- Use opaque IDs in logs. Never log request bodies that may hold student input.

## Retention
| Data | Rule |
|------|------|
| Rough work | Deleted 90 days after last edit |
| Tutor messages | Deleted after 90 days |
| Unfinished problems | Read-only after 30 days of inactivity |

Retention is enforced by scheduled jobs, not by hand.

## Guardian visibility
Guardians see aggregate and chapter-level progress only. Never transcripts, rough work or mistakes.

## Checklist for every spec
- [ ] Does this touch a student's data? Where is the consent check?
- [ ] Where is the data stored, and is it in India?
- [ ] Can any PII reach logs, traces, errors or an LLM prompt?
- [ ] What is the retention rule, and which job enforces it?
- [ ] What can a guardian see?
