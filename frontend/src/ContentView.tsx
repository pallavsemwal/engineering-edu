import { type ReactNode, useId } from 'react'
import type { Concept, Problem } from './api'
import { Maths, Prose } from './Maths'
import { ImageView } from './ImageView'

function Section({ name, children }: { name: string; children: ReactNode }) {
  const id = useId()
  return (
    <section aria-labelledby={id}>
      <h3 id={id}>{name}</h3>
      {children}
    </section>
  )
}

export function ConceptView({ concept }: { concept: Concept }) {
  const facts = [
    ['Name', concept.name],
    ['Subject', concept.subject],
    ['Unit', concept.unit],
    ['Chapter', concept.chapter],
    ['Prerequisites', concept.prerequisites.join(', ')],
  ]
  return (
    <>
      <Section name="Concept">
        <dl>
          {facts.map(([name, value]) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{value || '—'}</dd>
            </div>
          ))}
        </dl>
      </Section>
      <Section name="Likely Mistakes">
        {concept.misconceptions.map((mistake) => (
          <p key={mistake.code}>
            <Prose text={mistake.label} /> <code>{mistake.code}</code>
          </p>
        ))}
      </Section>
    </>
  )
}

const TYPES = { numeric: 'Numerical', mcq_single: 'Single-correct', mcq_multi: 'Multiple-correct' }

export function ProblemView({ problem }: { problem: Problem }) {
  const { hints } = problem
  return (
    <>
      <p className="about">
        {TYPES[problem.type]} · Difficulty {problem.difficulty} of 5 · {problem.estimated_minutes} min
      </p>
      <Section name="Question">
        <p className="question">
          <Prose text={problem.stem} />
        </p>
        {problem.images.map((image) => (
          <ImageView key={image.file} image={image} />
        ))}
      </Section>
      {problem.type === 'numeric' ? (
        <Section name="Answer">
          <p>
            {problem.answer.value} {problem.answer.unit} (accepts ± {problem.answer.tolerance})
          </p>
        </Section>
      ) : (
        <Section name="Options">
          <ul className="options">
            {problem.options.map((option) => {
              const right = problem.answer.keys.includes(option.key)
              return (
                <li key={option.key} className={right ? 'right' : undefined}>
                  <b>{option.key}</b> <Prose text={option.text} /> {right && <strong>Right answer</strong>}
                  <ImageView image={option.image} />
                </li>
              )
            })}
          </ul>
        </Section>
      )}
      <Section name="Solution">
        {problem.solution_steps.map((step, index) => (
          <div key={index}>
            {step.text && (
              <p>
                <Prose text={step.text} />
              </p>
            )}
            {step.latex && <Maths latex={step.latex} block />}
            <ImageView image={step.image} />
          </div>
        ))}
      </Section>
      <Section name="Hints">
        <ol>
          {[hints.nudge, hints.principle, hints.guided_step, hints.walkthrough].map((hint, index) => (
            <li key={index}>
              <Prose text={typeof hint === 'string' ? hint : hint.text} />
              {typeof hint !== 'string' && <ImageView image={hint.image} />}
            </li>
          ))}
        </ol>
      </Section>
      <Section name="Likely Mistakes">
        {problem.misconceptions.map((mistake, index) => (
          <p key={index}>
            If they answer <b>{[mistake.wrong_answer].flat().join(', ')}</b>: <Prose text={mistake.feedback} />{' '}
            <code>{mistake.code}</code>
          </p>
        ))}
      </Section>
      <Section name="Other explanations">
        {problem.alternate_explanations.map((explanation, index) => (
          <div key={index}>
            <p>
              <Prose text={explanation.text} />
            </p>
            <ImageView image={explanation.image} />
          </div>
        ))}
      </Section>
    </>
  )
}
