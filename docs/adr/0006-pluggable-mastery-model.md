# ADR-0006: Put Mastery behind an interface the ML team can implement

- Status: Accepted
- Date: 2026-12-17
- Deciders: Tech team

## Decision

The ML approach to Mastery is undecided. Fixed rules come first, behind an interface that any later model can implement.

- **In:** a student's Attempt history under an anonymous ID, with no name or email.
- **Out:** a Mastery score per Concept, a confidence level, the next revision date and suggested Problems.

## Consequences

- Every Attempt is recorded in full from day one, as training data.
- A new model can run silently beside the live one before it takes over.
- Assisted Solves never raise Mastery, whichever model is live.
