/** The tutor playground's calls. Types follow backend/app/api/attempts.py, tutor.py and playground.py. */
import { ApiError, type Api, messageIn } from './api'

export type Action = 'ask' | 'explain' | 'unlock_hint' | 'suggest_retry' | 'offer_fresh_problem'
export type Model = { job: 'tutor_decide' | 'tutor'; provider: string; model: string }
export type Student = { session_token: string; models: Model[] }

type Picture = { link: string; alt: string }
export type TutorHint = { number: number; text: string; image: Picture | null }
export type Offer = { code: string; concept: string }
export type Attempt = {
  id: string
  status: 'open' | 'solved' | 'read_only'
  problem: {
    code: string
    type: 'numeric' | 'mcq_single' | 'mcq_multi'
    question: string
    images: Picture[]
    unit: string | null
    options: { key: string; text: string; image: Picture | null }[]
  }
  hints: TutorHint[]
  hints_left: number
  solve: 'independent' | 'assisted' | null
}
export type Replies = { limit: number; left: number }

export type Call = Model & {
  instructions: string
  messages: { role: 'user' | 'assistant'; text: string }[]
  answer: string
  error: string | null
  input_tokens: number | null
  output_tokens: number | null
  cost_inr: number | null
  duration_ms: number
}
export type Decision = { action: Action; mistake: string | null; unlisted_mistake: string | null; problem: string | null }
/** How the tutor made one reply. */
export type TurnRecord = {
  turn_id: string
  allowed: Action[]
  choice: Decision | null
  fell_back: boolean
  calls: Call[]
  reply: string
  stopped: boolean
  failed: boolean
}

export type TutorEvent =
  | { name: 'text'; data: { text: string } }
  | { name: 'hint'; data: TutorHint }
  | { name: 'fresh_problem'; data: Offer }
  | { name: 'done'; data: { replies: Replies } }
  | { name: 'error'; data: { message: string } }

/** Every page of a list. */
export async function listAll<Item>(api: Api, path: string): Promise<Item[]> {
  const items: Item[] = []
  let after = ''
  for (;;) {
    const page = await api<{ items: Item[]; next: string | null }>('GET', `${path}?limit=100${after}`)
    items.push(...page.items)
    if (!page.next) return items
    after = `&after=${encodeURIComponent(page.next)}`
  }
}

/** Send a message, and hear about the reply while it is made. */
export async function talk(
  token: string,
  attemptId: string,
  text: string,
  onEvent: (event: TutorEvent) => void,
): Promise<void> {
  const response = await fetch(`/v1/student/attempts/${attemptId}/tutor/messages`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    body: JSON.stringify({ request_id: crypto.randomUUID(), text }),
  })
  if (!response.ok || !response.body) throw new ApiError(response.status, messageIn(await response.text()))
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let waiting = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) return
    const blocks = (waiting + value).split('\n\n')
    waiting = blocks.pop()! // the start of an event whose end hasn't arrived
    for (const block of blocks) {
      const [, name, data] = /^event: (.+)\ndata: (.+)$/.exec(block)!
      onEvent({ name, data: JSON.parse(data) } as TutorEvent)
    }
  }
}
