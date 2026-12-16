# Spec: <feature name>

- Ticket: ENG-xx
- Status: draft | in review | approved | built
- Owner:
- Last updated: YYYY-MM-DD

## Why
What problem this solves for students, guardians or the content team. One paragraph.

## What (intuition first)
How it works in plain words. Maths, if any, comes after the intuition.

## Out of scope

## API
Endpoints, request and response schemas. List endpoints are paginated.

## Data
Tables and columns, indexes, expected volume, retention.

## Compliance
- Consent check needed? (minors' data requires active guardian consent)
- PII involved, and how it stays out of logs, traces and LLM prompts
- What guardians can and cannot see

## Scale
Hot paths, anything over 300 ms moved to a job, caching, query counts.

## Edge cases

## Tests
Unit tests for each service rule, API tests per endpoint (happy path, edge cases, authz and
consent failures), and a query-count test for each list endpoint.

## Acceptance criteria
- [ ]

## Open questions
Product questions go to the product team. Don't invent behaviour.
