# ADR-0004: Keep the AI model swappable

- Status: Accepted
- Date: 2026-12-17
- Deciders: Tech team

## Decision

We have not chosen a model for the tutor. We will try several, from different providers, and compare them. The LLM gateway therefore hides the provider from the rest of the app, and changing model is a configuration change.

## Consequences

- Each job has its own model setting: tutoring, drafting Problems and checking answers. They can use different models.
- The tutor's graph and prompts must not depend on features only one provider has.
- Provider, model and region are all settings, so a later decision on where AI runs needs no redesign.
- Every request records its model, tokens, cost and response time.
- Models are compared on the same fixed set of made-up student conversations: answer leaks, correct diagnosis, invented physics, cost and speed.
- Adding a provider means writing one adapter and passing the shared gateway tests.
