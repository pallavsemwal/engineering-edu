import { type FormEvent, useState } from 'react'
import { type Api, explain } from './api'
import { Prose } from './Maths'
import type { Attempt } from './tutor'

const RESULTS = { correct: 'Correct', partly_right: 'Partly right', wrong: 'Wrong' }

type Props = { api: Api; attempt: Attempt; onChange: (attempt: Attempt) => void }

/** The Problem, with what a student can do about it, because it changes what the tutor may do. */
export function ProblemPanel({ api, attempt, onChange }: Props) {
  const { problem } = attempt
  const path = `/v1/student/attempts/${attempt.id}`
  const [number, setNumber] = useState('')
  const [options, setOptions] = useState<string[]>([])
  const [outcome, setOutcome] = useState('')
  const [error, setError] = useState('')

  const act = async (action: () => Promise<unknown>) => {
    try {
      await action()
      setError('')
      onChange(await api<Attempt>('GET', path))
    } catch (problem) {
      setError(explain(problem))
    }
  }

  const answer = (event: FormEvent) => {
    event.preventDefault()
    const given = problem.type === 'numeric' ? { number: number.trim() } : { options }
    return act(async () => {
      const marked = await api<{ result: keyof typeof RESULTS }>('POST', `${path}/answers`, {
        request_id: crypto.randomUUID(),
        ...given,
      })
      setOutcome(RESULTS[marked.result])
    })
  }

  const choose = (key: string, on: boolean) => {
    if (problem.type === 'mcq_single') setOptions([key])
    else setOptions(on ? [...options, key] : options.filter((each) => each !== key))
  }

  return (
    <section aria-label="Problem">
      <p className="about">
        {problem.code} · {attempt.solve ? `solved, ${attempt.solve}` : attempt.status.replace('_', ' ')}
      </p>
      <p className="question">
        <Prose text={problem.question} />
      </p>
      {problem.images.map((image) => (
        <figure key={image.link}>
          <img src={image.link} alt={image.alt} />
        </figure>
      ))}
      {attempt.status === 'open' && (
        <form onSubmit={answer}>
          {problem.type === 'numeric' ? (
            <label>
              Answer{problem.unit && ` in ${problem.unit}`}
              <input value={number} inputMode="decimal" onChange={(event) => setNumber(event.target.value)} />
            </label>
          ) : (
            problem.options.map((option) => (
              <label key={option.key} className="option">
                <input
                  type={problem.type === 'mcq_single' ? 'radio' : 'checkbox'}
                  name="option"
                  checked={options.includes(option.key)}
                  onChange={(event) => choose(option.key, event.target.checked)}
                />
                {option.key} <Prose text={option.text} />
                {option.image && <img src={option.image.link} alt={option.image.alt} />}
              </label>
            ))
          )}
          <div className="buttons">
            <button type="submit">Submit answer</button>
            {attempt.hints_left > 0 && (
              <button type="button" onClick={() => act(() => api('PUT', `${path}/hints/${attempt.hints.length + 1}`))}>
                Open Hint {attempt.hints.length + 1}
              </button>
            )}
          </div>
        </form>
      )}
      {outcome && <p role="status">{outcome}</p>}
      {error && <p role="alert">{error}</p>}
      <ol aria-label="Opened Hints">
        {attempt.hints.map((hint) => (
          <li key={hint.number}>
            <Prose text={hint.text} />
            {hint.image && <img src={hint.image.link} alt={hint.image.alt} />}
          </li>
        ))}
      </ol>
    </section>
  )
}
