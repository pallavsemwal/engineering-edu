import { useCallback, useMemo, useState } from 'react'
import { connect, explain } from './api'
import { PickProblem } from './PickProblem'
import { TryAgain } from './TryAgain'
import type { Attempt, Student } from './tutor'
import { TutorChat } from './TutorChat'
import { useLoaded } from './useLoaded'

const makeStudent = () => connect(null)<Student>('POST', '/dev/tutor/students')

/** Try the tutor as a made-up student, and see why it did what it did. Only in development. */
export default function Playground({ onClose }: { onClose: () => void }) {
  const student = useLoaded(makeStudent)

  return (
    <>
      <header>
        <h1>ProveIt</h1>
        <span>Tutor playground</span>
        <button type="button" className="quiet" onClick={onClose}>
          Leave the playground
        </button>
      </header>
      <main className="playground">
        {student.error && <TryAgain error={student.error} onTryAgain={student.reload} />}
        {student.data && <Desk key={student.data.session_token} student={student.data} onRestart={student.reload} />}
      </main>
    </>
  )
}

function Desk({ student, onRestart }: { student: Student; onRestart: () => void }) {
  const api = useMemo(() => connect(student.session_token), [student])
  const [attempt, setAttempt] = useState<Attempt | null>(null)
  const [error, setError] = useState('')
  const missing = student.models.filter((each) => each.provider === 'stand-in')

  const open = useCallback(
    async (problem: string) => {
      try {
        setAttempt(await api<Attempt>('POST', '/v1/student/attempts', { problem }))
        setError('')
      } catch (problem) {
        setError(explain(problem))
      }
    },
    [api],
  )

  return (
    <>
      {missing.length > 0 && (
        <p className="note">
          No AI model is set up for {missing.map((each) => (each.job === 'tutor' ? 'writing' : 'deciding')).join(' and ')}, so
          that step gives a fixed stand-in answer. Set <code>PROVEIT_LLM_TUTOR_DECIDE__…</code> and{' '}
          <code>PROVEIT_LLM_TUTOR__…</code> in <code>backend/.env</code>, then restart the backend.
        </p>
      )}
      <div className="toolbar">
        <PickProblem api={api} onOpen={open} />
        <button type="button" onClick={onRestart}>
          New student
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      {attempt && <TutorChat key={attempt.id} api={api} token={student.session_token} opened={attempt} onOpen={open} />}
    </>
  )
}
