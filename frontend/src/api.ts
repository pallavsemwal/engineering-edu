/** Calls the backend. Types follow backend/app/api/reviews.py and staff.py. */

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export type Kind = 'concepts' | 'problems'
export type Role = 'author' | 'approver' | 'admin'

export type Summary = {
  id: string
  code: string
  content_set: string
  version: number
  updated_at: string // send back exactly this text: a JavaScript Date would drop digits
}
export type Page = { items: Summary[]; next: string | null }

export type Mistake = { code: string; label: string }
export type Concept = {
  name: string
  subject: string
  unit: string | null
  chapter: string
  prerequisites: string[]
  misconceptions: Mistake[]
}

export type Key = 'A' | 'B' | 'C' | 'D'
export type Image = { file: string; alt: string }
/** Plain text, unless the Hint has an image. */
export type Hint = string | { text: string; image: Image }
export type Hints = Record<'nudge' | 'principle' | 'guided_step' | 'walkthrough', Hint>
type ProblemParts = {
  stem: string
  images: Image[]
  difficulty: number
  estimated_minutes: number
  solution_steps: { text: string; latex: string; image: Image | null }[]
  hints: Hints
  alternate_explanations: { style: string; text: string; image: Image | null }[]
}
export type NumericProblem = ProblemParts & {
  type: 'numeric'
  answer: { value: number; unit: string; tolerance: number }
  misconceptions: { code: string; wrong_answer: number; feedback: string }[]
}
export type ChoiceProblem = ProblemParts & {
  type: 'mcq_single' | 'mcq_multi'
  options: { key: Key; text: string; image: Image | null }[]
  answer: { keys: Key[] }
  misconceptions: { code: string; wrong_answer: Key[]; feedback: string }[]
}
export type Problem = NumericProblem | ChoiceProblem
export type Content = Concept | Problem

export type Draft = Summary & { contributors: string[]; content: Content; image_links: Record<string, string> }

export const isProblem = (content: Content): content is Problem => 'stem' in content

export type Api = <T = void>(method: string, path: string, body?: unknown) => Promise<T>

const UNKNOWN = 'Something went wrong. Please try again.'

/** `onSessionEnd` runs when the backend no longer accepts the session. */
export function connect(token: string | null, onSessionEnd: () => void = () => {}): Api {
  return async <T>(method: string, path: string, body?: unknown) => {
    const headers: Record<string, string> = {}
    if (token) headers.Authorization = `Bearer ${token}`
    if (body !== undefined) headers['Content-Type'] = 'application/json'

    const response = await fetch(path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    })
    const text = await response.text()
    if (response.ok) return (text ? JSON.parse(text) : undefined) as T
    if (response.status === 401 && token) onSessionEnd()
    throw new ApiError(response.status, messageIn(text))
  }
}

export function messageIn(text: string): string {
  try {
    return JSON.parse(text).message ?? UNKNOWN
  } catch {
    return UNKNOWN // not from our backend, such as a proxy that can't reach it
  }
}

/** A message that is safe to show. Browsers word their own network errors for developers. */
export const explain = (error: unknown) => (error instanceof ApiError ? error.message : UNKNOWN)
