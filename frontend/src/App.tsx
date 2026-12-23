import { useCallback, useMemo, useState } from 'react'
import { type Api, ApiError, connect, type Kind, type Role } from './api'
import { Queue } from './Queue'
import { Review } from './Review'
import { SignIn } from './SignIn'
import { TryAgain } from './TryAgain'
import { useLoaded } from './useLoaded'

export default function App() {
  // Only in memory, so a shared computer keeps nothing. Reloading the page means signing in again.
  const [token, setToken] = useState<string | null>(null)
  const signOut = useCallback(() => setToken(null), [])
  const api = useMemo(() => connect(token, signOut), [token, signOut])

  if (token) return <Staff api={api} onSignedOut={signOut} />
  return (
    <>
      <header>
        <h1>ProveIt</h1>
      </header>
      <main>
        <SignIn onSignedIn={setToken} />
      </main>
    </>
  )
}

/** Who is signed in, or null if they have no role that gives access to content. */
async function findReviewer(api: Api): Promise<{ id: string; roles: Role[] } | null> {
  try {
    const { roles } = await api<{ roles: Role[] }>('GET', '/v1/staff/me')
    if (!roles.includes('author') && !roles.includes('approver')) return null
    const { id } = await api<{ id: string }>('GET', '/v1/me')
    return { id, roles }
  } catch (error) {
    if (error instanceof ApiError && error.status === 403) return null
    throw error
  }
}

const TABS: [Kind, string][] = [
  ['concepts', 'Concepts'], // first, because a Concept must be approved before its Problems
  ['problems', 'Problems'],
]

function Staff({ api, onSignedOut }: { api: Api; onSignedOut: () => void }) {
  const reviewer = useLoaded(useCallback(() => findReviewer(api), [api]))
  const [kind, setKind] = useState<Kind>('concepts')
  const [openId, setOpenId] = useState<string | null>(null)

  const signOut = () => {
    // Forget the session here even if the backend can't be reached.
    api('POST', '/v1/auth/sign-out').catch(() => {})
    onSignedOut()
  }

  return (
    <>
      <header>
        <h1>ProveIt</h1>
        {reviewer.data && (
          <nav>
            {TABS.map(([tab, name]) => (
              <button
                key={tab}
                type="button"
                aria-pressed={kind === tab}
                onClick={() => {
                  setKind(tab)
                  setOpenId(null)
                }}
              >
                {name}
              </button>
            ))}
          </nav>
        )}
        <button type="button" className="quiet" onClick={signOut}>
          Sign out
        </button>
      </header>
      <main>
        {reviewer.error && <TryAgain error={reviewer.error} onTryAgain={reviewer.reload} />}
        {reviewer.data === null && (
          <p className="narrow">You don't have access to this. Ask an admin for a staff role.</p>
        )}
        {reviewer.data &&
          (openId ? (
            <Review
              key={openId}
              api={api}
              kind={kind}
              id={openId}
              me={reviewer.data.id}
              canDecide={reviewer.data.roles.includes('approver')}
              onDone={() => setOpenId(null)}
            />
          ) : (
            <Queue key={kind} api={api} kind={kind} onOpen={setOpenId} />
          ))}
      </main>
    </>
  )
}
