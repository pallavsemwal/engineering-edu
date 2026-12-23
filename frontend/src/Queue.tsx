import { useCallback, useState } from 'react'
import { type Api, explain, type Kind, type Page } from './api'
import { TryAgain } from './TryAgain'
import { useLoaded } from './useLoaded'

const day = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', timeZone: 'Asia/Kolkata' })

type Props = { api: Api; kind: Kind; onOpen: (id: string) => void }

export function Queue({ api, kind, onOpen }: Props) {
  const path = `/v1/staff/content/${kind}`
  const first = useLoaded(useCallback(() => api<Page>('GET', path), [api, path]))
  const [moreError, setMoreError] = useState('')

  if (first.error) return <TryAgain error={first.error} onTryAgain={first.reload} />
  if (!first.data) return <p>Loading…</p>
  const { items, next } = first.data
  if (items.length === 0) return <p className="empty">Nothing is waiting for review.</p>

  const showMore = async () => {
    try {
      const page = await api<Page>('GET', `${path}?after=${next}`)
      setMoreError('')
      first.setData({ items: [...items, ...page.items], next: page.next })
    } catch (error) {
      setMoreError(explain(error))
    }
  }

  return (
    <>
      <h2 id="queue">Waiting for review</h2>
      <ul className="queue" aria-labelledby="queue">
        {items.map((item) => (
          <li key={item.id}>
            <button type="button" onClick={() => onOpen(item.id)}>
              {item.code}
            </button>
            <span>Set: {item.content_set}</span>
            <span>Version {item.version}</span>
            <span>{day.format(new Date(item.updated_at))}</span>
          </li>
        ))}
      </ul>
      {moreError && <p role="alert">{moreError}</p>}
      {next && (
        <button type="button" onClick={showMore}>
          Show more
        </button>
      )}
    </>
  )
}
