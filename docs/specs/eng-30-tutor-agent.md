# Spec: Tutor agent

- Ticket: #30 (conversation) and #31 (choosing the next step). One spec, built as two tickets.
- Status: approved
- Owner: Tech team
- Last updated: 2026-12-23

## Why
A stuck student needs someone to find where their thinking went wrong and give just enough help. This is the part of
ProveIt that does that. It must help without giving the answer away, and work on any AI model we choose.

## What (intuition first)
Think of a teaching assistant who has read the question but was never given the answer sheet. A supervisor stands beside
them. The assistant decides how to help. The supervisor holds the answer key, hands over Hints one at a time, and stops
the assistant from saying anything they shouldn't.

The assistant is the AI model. The supervisor is our code.

**One turn**
1. The student opens the tutor. A fixed line asks how they approached the Problem. No AI is used for it.
2. The student writes back. Code checks consent, that the Attempt is theirs and open, and their limits.
3. Code gathers what the AI may see (below).
4. **Decide** (#31): the AI picks one action from the list code allows right now, and names the Likely Mistake or says it
   isn't sure.
5. **Act** (#31): code carries out the action, such as unlocking the next Hint.
6. **Write**: the AI writes the reply. Code checks each sentence before sending it.
7. Code saves the turn. The next message starts again at step 2.

LangGraph runs steps 4 to 6. In #30 the graph has only the Write step, and #31 adds Decide and Act.

### What the AI sees
| Sees | Never sees while locked |
| --- | --- |
| The question, its options and picture descriptions | The answer key and solution steps |
| Hints already unlocked | Hints still locked |
| The student's submitted answers, marked right or wrong, and their typed working | Alternate explanations, which can contain the answer |
| Names of the Concept's Likely Mistakes | **Which wrong answer each mistake leads to.** With three wrong options listed, the fourth is the answer |
| The last 12 turns (a setting) | The student's name, email, age or any ID |

When a submitted answer equals a Likely Mistake's wrong answer, code tells the AI which mistake it was. That is free and
more reliable than asking the AI.

### Actions (#31)
| Action | Allowed when | What code does |
| --- | --- | --- |
| Ask a question | Always | Nothing |
| Explain | Always | Limits the AI to rewording the question and unlocked Hints |
| Unlock the next Hint | A Hint is still locked | Unlocks it through #25 and shows the approved text |
| Suggest a retry | The Attempt is unsolved | Nothing |
| Offer a Fresh Problem | The Attempt is solved, or its solution was opened | Shows the Problem the AI picked |

- For a Fresh Problem, code first lists up to 5 approved, unseen Problems the student can access: the same Concept, or
  up to 2 from its prerequisites. The AI picks from that list, and any other choice is refused.
- After a failed Fresh Problem, the same actions apply to the new Attempt, and the AI is told what happened before.
- If the AI's decision is unreadable or not allowed, code asks once more, then falls back to asking the student a question.
- An unlisted mistake is put to the student as a question and saved for the content team.

### Stopping the answer from leaking
Hiding the answer isn't enough, because **a good model can solve the Problem itself.** So code, which does have the
answer key, checks every sentence before it is sent:
- **Numerical:** a number within the answer's tolerance, unless it is already in the question, an unlocked Hint or the
  student's own messages.
- **Multiple choice:** a sentence that calls an option right or wrong, or states the correct option's text as the answer.

A sentence that fails is dropped with everything after it, and the reply ends with a fixed line: submit your answer to find
out, or open the next Hint. If the student asks "is it 2.5?", the same line stops the AI from confirming it, because only the
answer key marks answers.

The check is cautious, so it also stops some harmless sentences. If the answer is 2, "there are 2 forces" is stopped unless
the student already has that number. #33 measures this too.

This check can't catch every wording. #33 measures how often answers get through, and that number decides whether a
model is good enough. The check stops once the solution is unlocked.

## Out of scope
- Daily reply limits (#32), comparing models (#33), Lessons (#35) and the Visitor sample (#37)
- Reading Notebook Photos
- Choosing the model

## API
| Endpoint | What it does |
| --- | --- |
| `GET /v1/student/attempts/{id}/tutor/messages` | The opening line and past turns, in pages |
| `POST /v1/student/attempts/{id}/tutor/messages` | Send a message and receive the reply as it is written |

The `POST` body is `{"request_id": "<uuid>", "text": "..."}`, with up to 2,000 characters. The reply is a stream of
server-sent events:

| Event | Data |
| --- | --- |
| `text` | The next checked sentence |
| `hint` | The Hint that was just unlocked (#31) |
| `fresh_problem` | The Problem on offer (#31) |
| `done` | The turn's ID, and whether the Attempt now counts as assisted |
| `error` | A plain message. Approved Hints still work |

- Sending the same `request_id` again returns the saved reply. It never asks the AI twice.
- Before the stream starts: 403 without consent, 404 for another student's Attempt, 409 if a reply is still being written
  or the Attempt is read-only, 429 when sending too fast.
- Browsers can't use `EventSource` with `POST`, so the frontend guide will show how to read the stream with `fetch`.

## Data
- `tutor_conversations`: account, Attempt (one conversation each), when it started.
- `tutor_turns`: conversation, account, `request_id`, the student's text, the reply, status (writing, done or failed),
  action, Likely Mistake code, the Hint or Fresh Problem shown, times. One row a turn, unique on conversation and `request_id`. The database allows only
  one turn being written per conversation. Indexed by creation time for clean-up.
- `unlisted_mistakes` (#31): Problem version, Concept code, a short description, the day. No account, Attempt or
  conversation.
- The Attempt's event log records that a reply was sent, a Hint unlocked or a Fresh Problem offered, without any text.

Volume: 3,000 students at 15 to 60 turns a day is at most 180,000 rows a day. Monthly partitions can wait.

LangGraph's own saving feature is not used. See ADR-0008.

## Compliance
- Both endpoints use the shared consent check.
- Conversations are deleted with the account and after 90 days (a setting). The clean-up job waits for legal to confirm
  the periods, as for all retention, and must be live before real students join.
- The AI gets no name or ID. A student can still type personal details, so the model must run in India before real
  students join. Until then, made-up text only.
- **LangGraph can send whole conversations to LangSmith, a service outside India,** if one environment variable is set.
  I confirmed this with a stand-in server. Code turns it off whatever the environment says, and a test proves it.
- Message text never reaches logs or error messages.
- An unlisted mistake's description is refused if it repeats a run of the student's words, or holds an email address or
  phone number, or the student's name. It stays after the account is deleted, because nothing links it to the student.
- Guardians and staff can't read conversations. No endpoint offers it.

## Scale
- Our rule sends anything over 300 ms to a background job. **Replies are an exception:** a job would have to pass each
  sentence back through Redis, for no gain. The API waits without blocking other requests.
- No database connection is held while the AI writes. Otherwise about 15 students at once would use up the pool.
- If the student closes the app, the reply still finishes and is saved. If the server restarts mid-reply, the turn is
  marked failed after a time limit and the student can send it again.
- LangGraph adds about 1.5 ms a turn, measured on a small graph, so almost all waiting is for the AI.
- #31 adds a second AI call each turn. It gets its own model setting, so a cheaper model can decide.

## Changes to existing parts
- **AI gateway (#19):** add streaming for both provider formats. Retry only before the first piece of text arrives.
  Record cost as now. Some services don't report tokens when streaming, so those are saved as unknown, not zero.
- **AI gateway (#31):** add a `tutor_decide` job. The decision is plain JSON checked by our code, so it needs no
  provider-specific feature (ADR-0004).
- **Settings:** turns remembered, message length, messages a minute, retention.
- **Code layout:** the graph lives in `services/tutor/`, the only place that may import LangGraph. A test enforces it.

## Edge cases
- The AI fails before writing anything: the turn is failed, and the Attempt stays unassisted.
- The AI fails halfway: the student keeps what was sent, and the Attempt is assisted. Code records "assisted" before the
  first sentence goes out, so it can't be missed.
- The student solves the Problem while the AI is deciding: no Hint is unlocked, and the tutor asks a question instead.
- The reply fails after a Hint was unlocked: the Hint stays open and counts as help. Sending the message again shows the same Hint.
- The student submits an answer while a reply is being written: whichever the database records first decides.
- The model's safety filter blocks the message: the student gets a clear message and approved Hints.
- No unseen Problems are left: the tutor isn't offered that action, and the app says so (#25).
- The Problem is replaced mid-conversation: the Attempt keeps its version, and so does the tutor.

## Tests
Through the HTTP API with real Postgres and Redis, and stand-in AI servers that stream in each provider's format:
- A full conversation, resuming after a restart, and repeating a request
- Two messages at once: one is refused
- Consent missing, and another student's Attempt
- Everything sent to the stand-in AI is searched for the answer, solution, locked Hints, wrong answers and student details
- The stand-in AI blurts out the answer in several wordings, and the student never receives it
- Failure before, during and after the first sentence
- Every action, plus an action that isn't allowed, an unreadable decision and a Problem not on the list
- LangSmith switched on in the environment, and nothing is sent

## Acceptance criteria
The criteria in #30 and #31 apply in full. This spec adds:
- [ ] A reply that contains the answer is stopped by code, even if the model worked it out alone
- [ ] Nothing about a conversation leaves for LangSmith
- [ ] No database connection is held while waiting for the AI

## Build order
1. #30, first PR: gateway streaming. It needs only #19, which is merged.
2. #30, second PR: conversation, Write step and answer check. Needs #25, which needs #24, #21 and #16.
3. #31: Decide and Act.

## Open questions
For the product team. The suggested answer is what we'd build if nobody objects, except question 1.
1. **What should happen if a student writes about self-harm or abuse?** Most are minors. We suggest a fixed message with
   helpline details, written by people and not by the AI. Product and legal need to agree the wording and whether anyone
   is told. This must be settled before real students join.
2. **Does the opening line count as help?** We suggest no: a solve becomes assisted from the first AI reply.
3. **Can the tutor offer a Problem from a prerequisite Concept,** or only the same one? Both. Agreed 2026-12-24.
