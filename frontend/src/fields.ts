/** What can be edited in a Concept or Problem, and how to put the typed text back into its content. */
import { type Content, isProblem, type Key } from './api'

export type Field = {
  label: string
  path: (string | number)[] // where the value is in the content
  type: 'long' | 'short' | 'number' | 'keys'
  value: string
}

export function fieldsOf(content: Content): Field[] {
  const field = (label: string, type: Field['type'], value: unknown, ...path: Field['path']): Field => ({
    label,
    type,
    path,
    value: [value].flat().join(', '),
  })

  if (!isProblem(content)) {
    return [
      field('Name', 'short', content.name, 'name'),
      ...content.misconceptions.map((mistake, n) =>
        field(`Label for ${mistake.code}`, 'long', mistake.label, 'misconceptions', n, 'label'),
      ),
    ]
  }

  const { answer, hints } = content
  return [
    field('Question', 'long', content.stem, 'stem'),
    ...(content.type === 'numeric'
      ? [
          field('Answer', 'number', content.answer.value, 'answer', 'value'),
          field('Unit', 'short', content.answer.unit, 'answer', 'unit'),
          field('Tolerance', 'number', content.answer.tolerance, 'answer', 'tolerance'),
        ]
      : content.options.map((option, n) =>
          field(`Option ${option.key}`, 'long', option.text, 'options', n, 'text'),
        )),
    ...content.solution_steps.flatMap((step, n) => [
      field(`Step ${n + 1} text`, 'long', step.text, 'solution_steps', n, 'text'),
      field(`Step ${n + 1} maths`, 'long', step.latex, 'solution_steps', n, 'latex'),
    ]),
    field('Hint 1', 'long', hints.nudge, 'hints', 'nudge'),
    field('Hint 2', 'long', hints.principle, 'hints', 'principle'),
    field('Hint 3', 'long', hints.guided_step, 'hints', 'guided_step'),
    field('Hint 4', 'long', hints.walkthrough, 'hints', 'walkthrough'),
    ...content.misconceptions.flatMap((mistake, n) => [
      field(
        `Wrong answer for ${mistake.code}`,
        'keys' in answer ? 'keys' : 'number',
        mistake.wrong_answer,
        'misconceptions',
        n,
        'wrong_answer',
      ),
      field(`Feedback for ${mistake.code}`, 'long', mistake.feedback, 'misconceptions', n, 'feedback'),
    ]),
    ...content.alternate_explanations.map((explanation, n) =>
      field(`Explanation ${n + 1}`, 'long', explanation.text, 'alternate_explanations', n, 'text'),
    ),
    field('Difficulty, from 1 to 5', 'number', content.difficulty, 'difficulty'),
    field('Minutes to solve', 'number', content.estimated_minutes, 'estimated_minutes'),
  ]
}

/** The message says which field to fix. */
export class NotANumber extends Error {}

/** A copy of the content with the typed values in it. `rightKeys` is only used for multiple choice. */
export function applyFields(content: Content, fields: Field[], rightKeys: Key[]): Content {
  const changed = structuredClone(content)
  for (const field of fields) {
    const last = field.path.at(-1)!
    // The path came from fieldsOf, so every part of it exists.
    let parent = changed as unknown as Record<string | number, unknown>
    for (const part of field.path.slice(0, -1)) parent = parent[part] as typeof parent
    parent[last] = parse(field)
  }
  if (isProblem(changed) && changed.type !== 'numeric') changed.answer.keys = [...rightKeys].sort()
  return changed
}

function parse({ type, label, value }: Field): unknown {
  if (type === 'keys') return value.toUpperCase().split(/[\s,]+/).filter(Boolean)
  if (type !== 'number') return value
  const number = Number(value)
  if (value.trim() === '' || !Number.isFinite(number)) {
    throw new NotANumber(`${label} should be a plain number, such as 2.5.`)
  }
  return number
}
