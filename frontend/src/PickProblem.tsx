import { useCallback, useState } from 'react'
import { type Api, explain } from './api'
import { TryAgain } from './TryAgain'
import { listAll } from './tutor'
import { useLoaded } from './useLoaded'

type Place = { code: string; name: string }
type Listed = { code: string; type: string; difficulty: number }

/** Choose a Chapter, then a Concept, then a Problem, from what students can see. */
export function PickProblem({ api, onOpen }: { api: Api; onOpen: (code: string) => void }) {
  const chapters = useLoaded(useCallback(() => listAll<Place>(api, '/v1/catalogue/chapters'), [api]))
  const [error, setError] = useState('')
  const [chapter, setChapter] = useState('')

  if (chapters.error) return <TryAgain error={chapters.error} onTryAgain={chapters.reload} />
  if (!chapters.data) return <p>Loading…</p>

  const loadSamples = async () => {
    try {
      await api('POST', '/dev/tutor/samples')
      setError('')
      chapters.reload()
    } catch (problem) {
      setError(explain(problem))
    }
  }
  const chosen = chapter || chapters.data[0]?.code
  return (
    <>
      {chosen ? (
        <>
          <Choose label="Chapter" value={chosen} from={chapters.data} onChange={setChapter} />
          <Concepts key={chosen} api={api} chapter={chosen} onOpen={onOpen} />
        </>
      ) : (
        <p>No approved Problems yet.</p>
      )}
      <button type="button" onClick={loadSamples}>
        Load sample Problems
      </button>
      {error && <p role="alert">{error}</p>}
    </>
  )
}

function Concepts({ api, chapter, onOpen }: { api: Api; chapter: string; onOpen: (code: string) => void }) {
  const concepts = useLoaded(
    useCallback(() => listAll<Place>(api, `/v1/catalogue/chapters/${encodeURIComponent(chapter)}/concepts`), [api, chapter]),
  )
  const [concept, setConcept] = useState('')
  if (concepts.error) return <TryAgain error={concepts.error} onTryAgain={concepts.reload} />
  if (!concepts.data) return <p>Loading…</p>
  const chosen = concept || concepts.data[0].code // a Chapter is only listed when it has Concepts
  return (
    <>
      <Choose label="Concept" value={chosen} from={concepts.data} onChange={setConcept} />
      <Problems key={chosen} api={api} concept={chosen} onOpen={onOpen} />
    </>
  )
}

function Problems({ api, concept, onOpen }: { api: Api; concept: string; onOpen: (code: string) => void }) {
  const problems = useLoaded(
    useCallback(() => listAll<Listed>(api, `/v1/catalogue/concepts/${encodeURIComponent(concept)}/problems`), [api, concept]),
  )
  const [problem, setProblem] = useState('')
  if (problems.error) return <TryAgain error={problems.error} onTryAgain={problems.reload} />
  if (!problems.data) return <p>Loading…</p>
  if (problems.data.length === 0) return <p>This Concept has no approved Problems.</p>
  const chosen = problem || problems.data[0].code
  const named = problems.data.map((each) => ({ code: each.code, name: `${each.code} (difficulty ${each.difficulty})` }))
  return (
    <>
      <Choose label="Problem" value={chosen} from={named} onChange={setProblem} />
      <button type="button" className="primary" onClick={() => onOpen(chosen)}>
        Open
      </button>
    </>
  )
}

type ChooseProps = { label: string; value: string; from: Place[]; onChange: (code: string) => void }

function Choose({ label, value, from, onChange }: ChooseProps) {
  return (
    <label>
      {label}
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        {from.map((each) => (
          <option key={each.code} value={each.code}>
            {each.name}
          </option>
        ))}
      </select>
    </label>
  )
}
