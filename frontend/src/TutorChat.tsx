import { type FormEvent, useCallback, useState } from 'react'
import { type Api, explain } from './api'
import { Prose } from './Maths'
import { ProblemPanel } from './ProblemPanel'
import { TryAgain } from './TryAgain'
import { type Attempt, type Offer, type Replies, talk, type TurnRecord, type TutorEvent, type TutorHint } from './tutor'
import { useLoaded } from './useLoaded'
import { WhyPanel } from './WhyPanel'

type Said = {
  text: string
  reply: string
  hint?: TutorHint | null
  fresh_problem?: Offer | null
  error?: string
  writing?: boolean
  record?: TurnRecord
}
type Past = { opening: string; replies: Replies; items: (Said & { id: string })[] }

type Props = { api: Api; token: string; opened: Attempt; onOpen: (problem: string) => void }

export function TutorChat({ api, token, opened, onOpen }: Props) {
  const messages = `/v1/student/attempts/${opened.id}/tutor/messages`
  const load = useCallback(async () => {
    const [past, records] = await Promise.all([api<Past>('GET', messages), readRecords(api, opened.id)])
    const turns = past.items.map((turn) => ({ ...turn, record: records.find((each) => each.turn_id === turn.id) }))
    return { ...past, turns: turns.reverse() }
  }, [api, messages, opened.id])
  const past = useLoaded(load)

  if (past.error) return <TryAgain error={past.error} onTryAgain={past.reload} />
  if (!past.data) return <p>Loading…</p>
  return <Conversation api={api} token={token} opened={opened} onOpen={onOpen} past={past.data} />
}

const readRecords = async (api: Api, attemptId: string) =>
  (await api<{ items: TurnRecord[] }>('GET', `/dev/tutor/attempts/${attemptId}/records`)).items

function Conversation({ api, token, opened, onOpen, past }: Props & { past: Past & { turns: Said[] } }) {
  const [attempt, setAttempt] = useState(opened)
  const [turns, setTurns] = useState<Said[]>(past.turns)
  const [replies, setReplies] = useState(past.replies)
  const [chosen, setChosen] = useState<number | null>(null) // none follows the newest
  const [text, setText] = useState('')
  const writing = turns.at(-1)?.writing ?? false
  const shown = chosen ?? turns.length - 1

  const change = (update: (turn: Said) => Partial<Said>) =>
    setTurns((all) => [...all.slice(0, -1), { ...all[all.length - 1], ...update(all[all.length - 1]) }])

  const hear = (event: TutorEvent) => {
    if (event.name === 'text') change((turn) => ({ reply: turn.reply + event.data.text }))
    if (event.name === 'hint') change(() => ({ hint: event.data }))
    if (event.name === 'fresh_problem') change(() => ({ fresh_problem: event.data }))
    if (event.name === 'error') change(() => ({ error: event.data.message }))
    if (event.name === 'done') setReplies(event.data.replies)
  }

  const send = async (event: FormEvent) => {
    event.preventDefault()
    if (!text.trim() || writing) return
    setTurns((all) => [...all, { text, reply: '', writing: true }])
    setChosen(null)
    setText('')
    let refused = false
    try {
      await talk(token, attempt.id, text, hear)
    } catch (error) {
      refused = true
      change(() => ({ error: explain(error) }))
    }
    try {
      const [records, now] = await Promise.all([
        readRecords(api, attempt.id),
        api<Attempt>('GET', `/v1/student/attempts/${attempt.id}`),
      ])
      setAttempt(now) // the tutor can unlock a Hint
      if (!refused) change(() => ({ record: records.at(-1) }))
    } catch (error) {
      change((turn) => ({ error: turn.error ?? explain(error) }))
    }
    change(() => ({ writing: false }))
  }

  return (
    <div className="desk">
      <ProblemPanel api={api} attempt={attempt} onChange={setAttempt} />
      <section aria-label="Conversation" className="chat">
        <p className="tutor">{past.opening}</p>
        {turns.map((turn, index) => (
          <article key={index} aria-label={`Turn ${index + 1}`}>
            <p className="student">{turn.text}</p>
            {turn.hint && (
              <p className="given">
                <strong>Hint {turn.hint.number}</strong> <Prose text={turn.hint.text} />
              </p>
            )}
            {turn.fresh_problem && (
              <button type="button" onClick={() => onOpen(turn.fresh_problem!.code)}>
                Open {turn.fresh_problem.code}
              </button>
            )}
            {turn.reply && (
              <p className="tutor">
                <Prose text={turn.reply} />
              </p>
            )}
            {turn.error && <p role="alert">{turn.error}</p>}
            {turn.writing && !turn.reply && <p className="about">Thinking…</p>}
            {turn.record && (
              <button type="button" className="quiet" aria-pressed={index === shown} onClick={() => setChosen(index)}>
                Why this reply?
              </button>
            )}
          </article>
        ))}
        <form onSubmit={send}>
          <label>
            Message as the student
            <textarea
              value={text}
              rows={2}
              onChange={(event) => setText(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey) send(event)
              }}
            />
          </label>
          <button type="submit" className="primary" disabled={writing}>
            Send
          </button>
          <span className="about">
            {replies.left} of {replies.limit} replies left today
          </span>
        </form>
      </section>
      <WhyPanel record={turns[shown]?.record} />
    </div>
  )
}
