# ADR-0008: Keep tutor conversations in our own tables

- Status: Accepted
- Date: 2026-12-23
- Deciders: Tech team

## Context
Tutor conversations must survive a restart, be deleted with the account and be deleted after 90 days. LangGraph (ADR-0002)
has a feature that saves a graph's state to Postgres by itself, called a checkpointer.

Its tables (version 3.3.0) have no link to our accounts and no date column. A conversation is stored after each step, as
JSON and as binary data. The library creates and changes those tables itself, outside our reviewed migrations.

## Decision
Save each conversation in our own `tutor_turns` table and don't use the checkpointer. Each student message is one complete
run of the graph, which starts from what our tables hold.

## Alternatives considered
- Use the checkpointer: less code to resume, but minors' messages would sit in several places that our deletion and
  retention rules can't see.
- Use both: two copies that can disagree, with the same deletion problem.

## Consequences
- Account deletion, retention and the "nothing personal is left" test work as they do for every other table.
- A graph can't pause halfway and wait for the student. It doesn't need to: waiting happens between runs.
- If the server restarts during a reply, that turn is lost and the student sends it again.
- Reconsider this if a later feature needs one run to last across several student messages.
