import { useEffect, useRef, useState } from 'react'
import { connect, explain } from './api'
import { showGoogleButton } from './google'

export function SignIn({ onSignedIn }: { onSignedIn: (token: string) => void }) {
  const button = useRef<HTMLDivElement>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    async function exchange(credential: string) {
      try {
        const session = await connect(null)<{ session_token: string }>('POST', '/v1/auth/google', {
          id_token: credential,
        })
        onSignedIn(session.session_token)
      } catch (problem) {
        setError(explain(problem))
      }
    }
    return showGoogleButton(button.current!, exchange, () =>
      setError("Google sign-in can't be loaded. Check your connection, then reload the page."),
    )
  }, [onSignedIn])

  return (
    <section className="narrow">
      <h2>Review content</h2>
      <p>Sign in with the Google account that has your staff role.</p>
      {error && <p role="alert">{error}</p>}
      <div ref={button} />
    </section>
  )
}
