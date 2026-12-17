# ADR-0002: Use LangGraph for the tutor

- Status: Accepted
- Date: 2026-12-17
- Deciders: Tech team

## Decision

The tutor will be built with LangGraph. It is agentic: the agent works out what went wrong and decides what the student should do next, for example after they fail a fresh problem.

The alternative was a fixed sequence in ordinary code with its state saved in Postgres. It would be simpler to test and resume, but it would not let the agent choose the next step.

## Consequences

- LangGraph is a new backend dependency.
- Model calls made inside the graph still go through the gateway in `backend/app/llm/`.
