# Rotational Motion content pack

Everything from the Rotational Motion research sheet, laid out in the ProveIt content format (see `content-format-guide.md`).

## What is inside

| Folder | What it holds |
| --- | --- |
| `content/physics/rotational-mechanics/` | One folder per concept (39), each with a `_concept.yaml`: code, name, prerequisites and 2 to 4 misconceptions. All set to `status: draft`. |
| `templates/` | The three blank templates from the format guide: `_concept.yaml`, `numeric-problem.yaml`, `mcq-problem.yaml`. |
| `chapter-data/` | Every sheet of the Excel file as YAML: concepts, 63 problem types, 127 JEE Main and 75 JEE Advanced past questions (paraphrased and tagged), coverage plan, teaching approaches, book map, research misconceptions, sources. |
| `research/` | The original Excel workbook. |

## How to add a problem

1. Copy `templates/numeric-problem.yaml` or `templates/mcq-problem.yaml` into the concept's folder.
2. Rename it to its id, for example `PHY-ROT-TORQUE_LEVER-0001.yaml`.
3. Use only misconception codes listed in that folder's `_concept.yaml`.
4. Pick a problem type and level from `chapter-data/problem-types.yaml` and `chapter-data/coverage-plan.yaml`.

## Open questions for engineering

- **Underscores in codes.** Concept names such as `PHY.ROT.TORQUE_LEVER` contain underscores, so problem ids become `PHY-ROT-TORQUE_LEVER-0001`. Please confirm the validator accepts this, or we will rename.
- **Concepts from other chapters.** Prerequisites point to codes that do not have concept files yet: `PHY.LOM.NEWTON_LAWS`, `PHY.LOM.MOMENTUM`, `PHY.LOM.FRICTION`, `PHY.LOM.IMPULSE`, `PHY.WEP.WORK_ENERGY`, `PHY.COL.COLLISIONS`, `PHY.KIN.CIRCULAR_MOTION`, `PHY.OSC.SHM`, `MATH.VEC.COMPONENTS`, `MATH.VEC.CROSS_PRODUCT`, `MATH.CALC.INTEGRATION`, `MATH.GEOM.COORDINATE`.
- **Chapter-level data.** `chapter-data/` has no place in the format yet. Problem types, levels and the past-question index could become fields (for example `problem_type` and `level` on each problem).

## Not included yet

- Problem files. Past questions are indexed, not copied, so their full text and answers still need to be written or licensed.
- JEE Main questions from 2002 to 2018, and a review of DC Pandey and Cengage.

Prepared 17 Dec 2026.
