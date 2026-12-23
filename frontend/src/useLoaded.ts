import { useCallback, useEffect, useState } from 'react'
import { explain } from './api'

type State<T> = { data?: T; error?: string }

/** Load something when the component appears, and again on `reload`. Keep `load` stable with useCallback. */
export function useLoaded<T>(load: () => Promise<T>) {
  const [state, setState] = useState<State<T>>({})
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let current = true // an answer that arrives after leaving the page is ignored
    load().then(
      (data) => current && setState({ data }),
      (error: unknown) => current && setState({ error: explain(error) }),
    )
    return () => {
      current = false
    }
  }, [load, attempt])

  const reload = useCallback(() => setAttempt((count) => count + 1), [])
  const setData = useCallback((data: T) => setState({ data }), [])
  return { ...state, reload, setData }
}
