import { useCallback, useState } from 'react'
import { type Api, ApiError, type Content, type Draft, explain, isProblem, type Kind } from './api'
import { ConceptView, ProblemView } from './ContentView'
import { EditForm } from './EditForm'
import { hasBrokenMaths } from './latex'
import { Pictures } from './pictures'
import { TryAgain } from './TryAgain'
import { useLoaded } from './useLoaded'

type Props = {
  api: Api
  kind: Kind
  id: string
  me: string
  canDecide: boolean
  onDone: () => void
}

export function Review({ api, kind, id, me, canDecide, onDone }: Props) {
  const base = `/v1/staff/content/${kind}`
  const loaded = useLoaded(useCallback(() => api<Draft>('GET', `${base}/${id}`), [api, base, id]))
  const [editing, setEditing] = useState(false)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [outdated, setOutdated] = useState(false)

  if (loaded.error) return <TryAgain error={loaded.error} onTryAgain={loaded.reload} />
  if (!loaded.data) return <p>Loading…</p>
  const draft = loaded.data

  const attempt = async (action: () => Promise<void>) => {
    setBusy(true)
    setError('')
    try {
      await action()
    } catch (problem) {
      setError(explain(problem))
      // Either it changed, or something else must happen first. Loading it again helps with both.
      setOutdated(problem instanceof ApiError && problem.status === 409)
    } finally {
      setBusy(false)
    }
  }
  const decide = (decision: 'approve' | 'reject', body: object = {}) =>
    attempt(async () => {
      await api('POST', `${base}/${draft.id}/${decision}`, { updated_at: draft.updated_at, ...body })
      onDone()
    })
  const save = (content: Content) =>
    attempt(async () => {
      loaded.setData(
        await api<Draft>('PUT', `${base}/${draft.id}`, { updated_at: draft.updated_at, content }),
      )
      setEditing(false)
    })
  const reject = () => {
    if (note.trim()) return decide('reject', { note: note.trim() })
    setError('Write a note first, so the author knows what to fix.')
  }
  const loadLatest = () => {
    setError('')
    setOutdated(false)
    setEditing(false)
    loaded.reload()
  }

  const problems = (
    <>
      {error && <p role="alert">{error}</p>}
      {outdated && (
        <button type="button" onClick={loadLatest}>
          Load the latest
        </button>
      )}
    </>
  )
  if (editing) {
    const cancel = () => {
      setEditing(false)
      setError('')
    }
    return (
      <EditForm code={draft.code} content={draft.content} busy={busy} onSave={save} onCancel={cancel}>
        {problems}
      </EditForm>
    )
  }

  const { content } = draft
  return (
    <>
      <button type="button" className="quiet back" onClick={onDone}>
        Back to the queue
      </button>
      <h2>{draft.code}</h2>
      <p className="about">
        Set: {draft.content_set} · Version {draft.version}
      </p>
      {hasBrokenMaths(content) && !error && (
        <p role="alert">Some maths here can't be shown. It is marked below.</p>
      )}
      {problems}
      <div className="columns">
        <div>
          {isProblem(content) ? (
            <Pictures value={{ links: draft.image_links, reload: loaded.reload }}>
              <ProblemView problem={content} />
            </Pictures>
          ) : (
            <ConceptView concept={content} />
          )}
        </div>
        <aside>
          {canDecide && draft.contributors.includes(me) && (
            <p>You worked on this, so someone else must approve it.</p>
          )}
          {canDecide && !draft.contributors.includes(me) && (
            <button type="button" className="primary" disabled={busy} onClick={() => decide('approve')}>
              Approve
            </button>
          )}
          {canDecide && (
            <>
              <label>
                Note for the author
                <textarea maxLength={2000} value={note} onChange={(event) => setNote(event.target.value)} />
              </label>
              <button type="button" disabled={busy} onClick={reject}>
                Reject
              </button>
            </>
          )}
          <button type="button" disabled={busy} onClick={() => setEditing(true)}>
            Edit
          </button>
        </aside>
      </div>
    </>
  )
}
