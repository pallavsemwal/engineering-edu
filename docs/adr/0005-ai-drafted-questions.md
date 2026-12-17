# ADR-0005: AI can draft Problems, but a teacher approves each one

- Status: Accepted
- Date: 2026-12-17
- Deciders: Tech team

## Decision

Problems are drafted in batches by AI or written by teachers. A second AI run solves each one without seeing the proposed answer, and mismatches are flagged. An Approver then checks the question, answer, solution and hints. Nothing goes live automatically.

Writing everything by hand would be safer but too slow for 200 to 500 Problems per Chapter.

## Consequences

- We need an approver screen that renders maths properly.
- Teacher-written Problems follow the same path.
- The author and Approver of a Problem must be different.
- The live tutor still cannot create Problems.
