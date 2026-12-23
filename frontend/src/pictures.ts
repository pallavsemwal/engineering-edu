import { createContext } from 'react'

/** The short-lived link to each image, by file name, and how to get new ones. */
export const Pictures = createContext<{ links: Record<string, string>; reload: () => void }>({
  links: {},
  reload: () => {},
})
