/** A stand-in for Google's sign-in script: https://developers.google.com/identity/gsi/web/reference/js-reference */
import { vi } from 'vitest'
import { GOOGLE_CREDENTIAL } from './backend'

export const CLIENT_ID = 'proveit-test.apps.googleusercontent.com'

export function fakeGoogle(credential = GOOGLE_CREDENTIAL) {
  vi.stubEnv('VITE_GOOGLE_CLIENT_ID', CLIENT_ID)
  let config: { client_id: string; callback: (answer: { credential: string }) => void }
  const id = {
    initialize: (options: typeof config) => {
      config = options
    },
    renderButton: (parent: HTMLElement) => {
      const button = document.createElement('button')
      button.textContent = 'Sign in with Google'
      button.onclick = () => {
        if (config.client_id === CLIENT_ID) config.callback({ credential })
      }
      parent.replaceChildren(button)
    },
  }
  vi.stubGlobal('google', { accounts: { id } })
}
