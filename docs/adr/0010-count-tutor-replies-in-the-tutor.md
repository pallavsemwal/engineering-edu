# ADR-0010: Count tutor replies in the tutor, not the AI gateway

- Status: Accepted
- Date: 2026-12-25
- Deciders: Pallav Semwal, tech team

## Context
ADR-0001 said the daily limit on tutor replies lives in the AI gateway. Since then, one reply has come to take two or three
AI calls: one or two to decide what helps next, and one to write. The gateway also isn't told which student is asking, so that its
records hold nothing personal.

## Decision
Count replies in `services/tutor/allowance.py`, from the turns already saved in `tutor_turns`. The gateway still records the tokens
and cost of every call.

A lock for each student in Postgres makes their messages wait for each other while the count is checked, so the limit holds when
several arrive at once. The numbers and rules are settings.

## Alternatives considered
- Count in the gateway: it would count AI calls, not replies, and would need to know who the student is.
- Count in Redis: faster, but it is a second copy that can disagree with the saved turns, and a failed reply must be given back.

## Consequences
- A failed or lost reply needs no correction, because the count is worked out from each turn's status.
- Changing a limit takes effect for the current day as soon as the server restarts with the new setting.
- The Visitor sample (#37) has no account, so it needs its own count. Its total daily budget can still live in the gateway.
