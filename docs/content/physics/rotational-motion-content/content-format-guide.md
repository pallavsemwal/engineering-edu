# Content format guide for the ProveIt pilot

Dec 16, 2026 · @Pallav Semwal

Every pilot problem is one text file in YAML format, and every concept has one concept file. The system checks each file automatically and explains any error in plain English, so nothing reaches students until a reviewer approves it.

## Quick start and folder layout

Copy the three template files (a concept file, a numeric problem and a multiple-choice problem), rename them, and fill in the fields. Any plain text editor works; VS Code is recommended because it highlights YAML.

1. Create one folder per concept, inside its subject and chapter.
2. Put one `_concept.yaml` in it, listing the concept's prerequisites and known misconceptions.
3. Add one file per problem, named after its `id`, plus any image files it uses.
4. Set `review.status` to `in_review` when the problem is ready for a reviewer.

```text
content/
  physics/
    rotational-mechanics/
      torque/
        _concept.yaml
        PHY-ROT-TORQUE-0001.yaml
        PHY-ROT-TORQUE-0002.yaml
        lever-30deg.svg
      moment-of-inertia/
        _concept.yaml
        ...
```

**Naming.** Concept codes are `SUBJECT.CHAPTER.CONCEPT` in capitals (for example `PHY.ROT.TORQUE`). Problem ids are the concept code with dashes plus a 4-digit number (`PHY-ROT-TORQUE-0001`). Folder and image names use lowercase letters, digits and dashes only. An id is never reused, even after a problem is deleted.

## Concept file

Each concept has one `_concept.yaml`. Its misconception list is closed: problems can only use the codes listed here, which keeps the tutor's diagnoses consistent across problems.

| Field | Required | What to write |
| --- | --- | --- |
| `concept` | Yes | The concept code, for example `PHY.ROT.TORQUE` |
| `name` | Yes | The name students see |
| `subject`, `chapter` | Yes | As they appear in the syllabus |
| `unit` | Yes, unless given on upload | The Unit the chapter is in, for example `Mechanics` |
| `prerequisites` | Yes, can be empty | Concept codes a student needs first |
| `misconceptions` | Yes, at least 2 | Each has a `code` (capitals and underscores) and a one-line `label` |
| `review` | Yes | Same as for problems (see Review workflow) |

```yaml
concept: PHY.ROT.TORQUE
name: Torque
subject: Physics
chapter: Rotational mechanics
prerequisites:
  - MATH.VEC.COMPONENTS
  - MATH.TRIG.BASIC
misconceptions:
  - code: TORQUE_FULL_FORCE
    label: Uses the full force instead of its perpendicular component
  - code: TORQUE_SIN_COS_SWAP
    label: Uses cos of the angle where sin is needed
  - code: TORQUE_WRONG_ARM
    label: Uses the wrong distance as the lever arm
review: {status: draft, author: "", reviewer: ""}
```

## Problem file

A problem file holds the question, the answer, a step-by-step solution, four hints, likely wrong answers with feedback, and at least one alternate explanation. The full worked solution students can request is built from the steps, so it is not written separately.

| Field | Required | What to write |
| --- | --- | --- |
| `id` | Yes | Unique id, same as the file name |
| `version` | Yes | Start at 1; add 1 for any change after approval |
| `concept` | Yes | Main concept code; must have a `_concept.yaml` |
| `also_tests` | No | Other concept codes the problem needs |
| `difficulty` | Yes | 1 (easy) to 5 (hard) |
| `type` | Yes | `numeric`, `mcq_single` or `mcq_multi` |
| `source` | Yes | `original`, `pyq` (past paper) or `adapted` |
| `source_ref` | For `pyq` and `adapted` | Paper, year and question number |
| `estimated_minutes` | Yes | Time a typical student needs |
| `stem` | Yes | The question text |
| `images` | No | See Images and diagrams |
| `options` | For multiple choice | Each with a `key` (A to D) and `text` |
| `answer` | Yes | Numeric: `value`, `unit`, `tolerance` (how far either side is accepted, so 0.01 means ±0.01). Multiple choice: `keys`, for example `[D]` |
| `solution_steps` | Yes, at least 1 | Each step has `text`, `latex` or both; the last step must reach the answer |
| `hints` | Yes, all four | `nudge` (a question), `principle` (the idea), `guided_step` (the first move), `walkthrough` (nearly the whole method, without the final number) |
| `misconceptions` | Yes, at least 1 | A `code` from the concept file, the `wrong_answer` it produces, and `feedback` that asks rather than tells |
| `alternate_explanations` | Yes, at least 1 | `style` is `analogy`, `diagram_first` or `algebra_first`, plus `text` |
| `review` | Yes | `status`, `author`, `reviewer`, `notes` |

**Full example: a numeric problem**

```yaml
id: PHY-ROT-TORQUE-0001
version: 1
concept: PHY.ROT.TORQUE
also_tests: [MATH.VEC.COMPONENTS]
difficulty: 2
type: numeric
source: original
source_ref: ""
estimated_minutes: 3
stem: |
  A force of $10\,\text{N}$ acts at $30^\circ$ to a $0.5\,\text{m}$ lever.
  Find the magnitude of the torque about the pivot.
images:
  - file: lever-30deg.svg
    alt: |
      A lever 0.5 m long, pivot at the left end. A 10 N force acts at the right end at 30 degrees to the lever.
    placement: stem
answer:
  value: 2.5
  unit: N m
  tolerance: 0.01
solution_steps:
  - text: |
      Only the part of the force perpendicular to the lever turns it.
    latex: |
      F_\perp = F\sin\theta = 10\sin 30^\circ = 5\,\text{N}
  - text: |
      Multiply by the lever arm.
    latex: |
      \tau = rF_\perp = 0.5 \times 5 = 2.5\,\text{N m}
hints:
  nudge: |
    If you pushed straight along the lever, would it turn?
  principle: |
    Torque uses only the part of the force perpendicular to the lever.
  guided_step: |
    Work out $10\sin 30^\circ$ first.
  walkthrough: |
    The perpendicular part of the force is $10\sin 30^\circ = 5\,\text{N}$. Multiply it by the $0.5\,\text{m}$ lever arm.
misconceptions:
  - code: TORQUE_FULL_FORCE
    wrong_answer: 5
    feedback: |
      That uses the whole 10 N. Which part of the force actually turns the lever?
  - code: TORQUE_SIN_COS_SWAP
    wrong_answer: 4.33
    feedback: |
      Check which angle you used. Is the turning part of the force opposite or next to the $30^\circ$ angle?
alternate_explanations:
  - style: analogy
    text: |
      Push a door along its face towards the hinge and it will not swing. Only the push across the door turns it.
review:
  status: draft
  author: ""
  reviewer: ""
  notes: ""
```

**Multiple choice differs only in two places:** add `options` and give the answer as keys.

```yaml
type: mcq_single
options:
  - key: A
    text: $0^\circ$
  - key: B
    text: $30^\circ$
  - key: C
    text: $60^\circ$
  - key: D
    text: $90^\circ$
answer:
  keys: [D]
misconceptions:
  - code: TORQUE_FULL_FORCE
    wrong_answer: A
    feedback: |
      At $0^\circ$ the force points along the lever. Would the lever turn?
```

## Images and diagrams

Images are separate files in the same folder as the problem; the YAML only names them. Every image needs alt text, because students using screen readers and the AI tutor both rely on it to understand the picture.

```yaml
images:
  - file: lever-30deg.svg
    alt: |
      A lever 0.5 m long, pivot at the left end. A 10 N force acts at the right end at 30 degrees to the lever.
    placement: stem          # always stem: this list is only for the question
```

An image for an option, step, hint or explanation sits inside that item instead:

```yaml
solution_steps:
  - text: |
      Split the force into two parts.
    image:
      file: lever-components.svg
      alt: |
        The 10 N force split into 5 N perpendicular to the lever and 8.66 N along it.
```

In a hint, move the words into `text` and put the image beside them. A hint without an image stays as it is.

```yaml
hints:
  nudge:
    text: |
      If you pushed straight along the lever, would it turn?
    image:
      file: push-along.svg
      alt: |
        A lever with a force pointing along it, towards the pivot.
```

| Rule | Detail |
| --- | --- |
| Format | SVG for diagrams and graphs; PNG or JPG only for photos or scans |
| Size | At most 500 KB. PNG and JPG at most 1600 px wide |
| Drawing | Plain SVG: shapes, lines and text only. No scripts, animation, embedded pictures, or links to fonts or other files |
| Alt text | Describe what matters for solving: lengths, angles, directions, labels |
| Answer safety | The image in the stem must not show the answer or the key step |
| Rights | Images from past papers or books need the same permission check as their text |
| Changes | Replacing an approved image counts as a change: add 1 to `version` |

## Writing maths and text safely

The safest habit is to write every piece of text after a `|` on its own indented lines; then any LaTeX, colon or quote is read exactly as typed.

- **Maths inside text** goes between `$` signs, as in the examples. The `latex` field of a step holds maths only, without `$` signs.
- **Units** use `\,\text{N}`, `\,\text{m}`, `\text{N m}` so they display upright and spaced.
- **Indentation** uses spaces, never tabs. Lines under a `|` are indented 2 more spaces than the field name.
- **Short one-line values** such as `$0^\circ$` or `N m` can stay on the same line. If a value contains ` :  ` or `#`, or starts with `[`, `{`, `*`, `&` or a quote, move it under a `|`.
- **Numbers** in `answer` and `wrong_answer` are plain numbers (`2.5`), not text with units.
- **Language** is simple Indian English at class 11 to 12 level. Feedback and hints ask questions rather than state the answer.

The validator flags broken YAML and LaTeX that will not display, with the line number.

## Review workflow, statuses and versions

Only problems with `status: approved` reach students, and the author and reviewer must be different people.

| Status | Set by | Meaning |
| --- | --- | --- |
| `draft` | Author | Being written; the validator still checks it |
| `in_review` | Author | Ready for a reviewer |
| `approved` | Reviewer | Checked and live for students |
| `rejected` | Reviewer | Will not be used; reason in `notes` |

**What the reviewer checks:** the answer and every step are correct, the four hints build up without giving the final number, each misconception's wrong answer really follows from that mistake, the alternate explanation is accurate, and the alt text describes everything needed to solve.

**Versions.** Any change to an approved problem, including its images, adds 1 to `version` and sends it back to `in_review`. Student records keep the version they saw, so a corrected answer key can be applied to past attempts.

**Automatic checks before review:** required fields present, codes exist in the concept file, image files exist with alt text and within size, LaTeX displays, and for numeric problems the last solution step matches `answer.value`.

## Checklist before submitting a problem

- [ ] File name matches `id`, and the id has never been used before
- [ ] Answer is correct, with unit and tolerance for numeric problems
- [ ] Solution steps are complete and the last step reaches the answer
- [ ] All four hints filled; none states the final answer
- [ ] At least one misconception, using a code from `_concept.yaml`, with feedback that asks a question
- [ ] At least one alternate explanation
- [ ] Every image has alt text and is within the size limit
- [ ] Source and permission recorded for past-paper or adapted problems
- [ ] `review.status` set to `in_review` and `author` filled in
