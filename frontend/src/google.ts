/** Google's own sign-in button: https://developers.google.com/identity/gsi/web/reference/js-reference */

const SCRIPT = 'https://accounts.google.com/gsi/client'

type GoogleId = {
  initialize: (options: { client_id: string; callback: (answer: { credential: string }) => void }) => void
  renderButton: (parent: HTMLElement, options: { theme: string; size: string }) => void
}
declare global {
  interface Window {
    google?: { accounts: { id: GoogleId } }
  }
}

/** Show the button in `parent`. Returns a function that stops waiting for Google's script. */
export function showGoogleButton(
  parent: HTMLElement,
  onCredential: (credential: string) => void,
  onUnavailable: () => void,
): () => void {
  const show = () => {
    const id = window.google?.accounts.id
    if (!id) return onUnavailable()
    id.initialize({
      client_id: import.meta.env.VITE_GOOGLE_CLIENT_ID,
      callback: ({ credential }) => onCredential(credential),
    })
    id.renderButton(parent, { theme: 'outline', size: 'large' })
  }
  if (window.google) {
    show()
    return () => {}
  }
  const script = document.createElement('script')
  script.src = SCRIPT
  script.async = true
  script.addEventListener('load', show)
  script.addEventListener('error', onUnavailable)
  document.head.append(script)
  return () => {
    script.removeEventListener('load', show)
    script.removeEventListener('error', onUnavailable)
    script.remove()
  }
}
