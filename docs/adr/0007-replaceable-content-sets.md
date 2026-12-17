# ADR-0007: Make all content replaceable, in Content Sets

- Status: Accepted
- Date: 2026-12-17
- Deciders: Tech team

## Context
We have an existing question bank we can start from, but it will be regenerated at better quality. Replacing it must not
need code changes, and must not damage students' progress or past work.

The bank has 52,182 questions, of which 44,948 are marked live. 797 of those cover Rotational Motion and the chapter
before it. Of the live ones:
- 96% have an explanation and 16% look numerical.
- Only 12% have a hint, and those are single hints. None has a separate list of Likely Mistakes.
- Maths is in MathML inside HTML, while our format uses LaTeX.
- 21% use images, many stored on servers we don't control.

## Decision
- Every Problem and piece of teaching material belongs to a **Content Set**, such as "starter" or "regenerated v1".
- One set is live for each Concept. Staff switch it without a code change, and can switch back.
- **Concepts are the fixed point.** Their codes stay the same across sets. Mastery, revision and plans attach to
  Concepts, never to a set.
- A replaced set is retired, not deleted. Past Attempts keep the exact Problem version they used, and a student can
  finish an Attempt that is already open.
- Every source goes through a small converter into our one content format. The rest of the app knows only that format,
  so a new source means a new converter and nothing else.
- Every set follows the same approval rule (ADR-0005). Imported questions start as drafts, whatever their old status.

## Alternatives considered
- Copy the old tables and edit questions in place: quickest, but ties us to the old structure and breaks past Attempts.
- One bank with a "source" label: no clean way to switch, compare or roll back.

## Consequences
- The old bank can be used for development now, and regenerated content later replaces it one Concept at a time.
- Starter questions lack our four Hints and Likely Mistakes. They stay drafts until AI drafting (#20) or the content team
  adds them and an Approver checks them.
- Old topics must be mapped to our Concept codes. Questions that can't be mapped are reported, not guessed.
- Images must be copied into our own storage during import.
- If regenerated content splits or merges Concepts, progress needs an explicit mapping. Keep Concept codes stable.
- The old project's student attempt files are never imported.
