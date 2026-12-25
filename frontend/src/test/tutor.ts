/**
 * A stand-in for the parts of the backend that the tutor playground uses, at the network. It follows
 * backend/app/api/attempts.py, tutor.py, catalogue.py and playground.py.
 * The end-to-end test in e2e/ runs the same path against the real backend.
 */
import { vi } from 'vitest'
import type { Call as AiCall, Decision, TurnRecord } from '../tutor'

export const NUMERIC = 'PHY-TST-TORQUE_LEVER-0001'
export const CHOICE = 'PHY-TST-TORQUE_LEVER-0002'
export const MULTI = 'PHY-TST-TORQUE_LEVER-0003'
export const OPENING = 'How did you approach this Problem?'

type Event = [name: string, data: unknown]
/** What the tutor does with the next message. */
export type Plan = { events: Event[]; record?: Partial<TurnRecord>; choice?: Partial<Decision>; hold?: Promise<void> }
type Sent = { method: string; path: string; token: string | null; body: any }

export const aiCall = (changes: Partial<AiCall> = {}): AiCall => ({
  job: 'tutor',
  provider: 'openai',
  model: 'writer-model',
  instructions: 'You are a tutor.',
  messages: [{ role: 'user', text: 'I am stuck.' }],
  answer: 'Which way does it push?',
  error: null,
  input_tokens: 900,
  output_tokens: 40,
  cost_inr: 0.0123,
  duration_ms: 1234,
  ...changes,
})

const PROBLEMS: Record<string, object> = {
  [NUMERIC]: { type: 'numeric', unit: 'N m', options: [], images: [{ link: '/v1/images/lever', alt: 'A lever' }] },
  [CHOICE]: { type: 'mcq_single', unit: null, images: [], options: options() },
  [MULTI]: { type: 'mcq_multi', unit: null, images: [], options: options() },
}

function options() {
  return [
    { key: 'A', text: '$0^\\circ$', image: null },
    { key: 'B', text: '$90^\\circ$', image: { link: '/v1/images/right', alt: 'A right angle' } },
  ]
}

export class TutorBackend {
  readonly sent: Sent[] = []
  plans: Plan[] = []
  models = [
    { job: 'tutor_decide', provider: 'openai', model: 'decider-model' },
    { job: 'tutor', provider: 'openai', model: 'writer-model' },
  ]
  /** Codes by Chapter and Concept. */
  catalogue: Record<string, Record<string, string[]>> = {
    'PHY.TST': { 'PHY.TST.LEVER': [NUMERIC, CHOICE, MULTI], 'PHY.TST.EMPTY': [] },
    'PHY.TWO': { 'PHY.TWO.SPIN': ['PHY-TWO-SPIN-0001'] },
  }
  pageSize = 100
  private students = 0
  private hints = 0
  private solved = false
  private readonly turns: object[] = []
  private readonly records: TurnRecord[] = []
  private readonly refusals: { method: string; path: RegExp; status: number; message: string }[] = []

  constructor() {
    vi.stubGlobal('fetch', this.fetch)
  }

  refuse(method: string, path: RegExp, message: string, status = 500) {
    this.refusals.push({ method, path, status, message })
  }

  calls = (method: string, path: RegExp) => this.sent.filter((each) => each.method === method && path.test(each.path))

  private readonly fetch = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const { pathname: path, searchParams: query } = new URL(String(input), 'http://localhost')
    const method = init?.method ?? 'GET'
    const token = new Headers(init?.headers).get('Authorization')
    const body = init?.body ? JSON.parse(String(init.body)) : undefined
    this.sent.push({ method, path, token, body })

    const refusal = this.refusals.findIndex((each) => each.method === method && each.path.test(path))
    if (refusal >= 0) {
      const [{ status, message }] = this.refusals.splice(refusal, 1)
      return Response.json({ code: 'refused', message, request_id: 'request-1' }, { status })
    }
    if (path === '/dev/tutor/students') {
      this.students += 1
      return Response.json({ session_token: `student-${this.students}`, models: this.models }, { status: 201 })
    }
    if (path === '/dev/tutor/samples') {
      this.catalogue['PHY.PLAYGROUND'] = { 'PHY.PLAYGROUND.TORQUE': ['PHY-PLAYGROUND-TORQUE-0001'] }
      return new Response(null, { status: 204 })
    }
    if (path.startsWith('/v1/catalogue/')) return this.list(path, query)
    if (path === '/v1/student/attempts') return Response.json(this.attempt(body.problem))
    const [, id, rest] = /attempts\/([^/]+)(.*)$/.exec(path)!
    if (rest === '/records') return Response.json({ items: this.records })
    if (rest === '/tutor/messages' && method === 'POST') return this.reply(body.text)
    if (rest === '/tutor/messages') {
      return Response.json({ opening: OPENING, replies: { limit: 60, left: 60 }, items: this.turns.toReversed(), next: null })
    }
    if (rest === '/answers') {
      this.solved = body.number === '2.5' || String(body.options) === 'B'
      return Response.json({ id: 'answer-1', result: this.solved ? 'correct' : 'wrong', status: 'open' })
    }
    if (rest.startsWith('/hints/')) {
      this.hints = Number(rest.at(-1))
      return Response.json(hint(this.hints))
    }
    return Response.json(this.attempt(id))
  }

  private list(path: string, query: URLSearchParams): Response {
    const [, chapter, concept] = /(?:chapters\/([^/]+)\/concepts|concepts\/([^/]+)\/problems)$/.exec(path) ?? []
    const concepts = Object.assign({}, ...Object.values(this.catalogue))
    const codes: string[] = concept ? concepts[concept] : Object.keys(chapter ? this.catalogue[chapter] : this.catalogue)
    const rest = codes.filter((code) => code > (query.get('after') ?? ''))
    const page = rest.slice(0, this.pageSize)
    const items = page.map((code) => ({ code, name: `Name of ${code}`, type: 'numeric', difficulty: 2 }))
    return Response.json({ items, next: rest.length > page.length ? page.at(-1) : null })
  }

  /** The Problem's code is also its Attempt's ID here. */
  private attempt(code: string) {
    return {
      id: code,
      status: this.solved ? 'solved' : 'open',
      problem: { code, question: 'Find the torque at $30^\\circ$.', ...(PROBLEMS[code] ?? PROBLEMS[NUMERIC]) },
      hints: Array.from({ length: this.hints }, (_, index) => hint(index + 1)),
      hints_left: 4 - this.hints,
      solve: this.solved ? 'independent' : null,
    }
  }

  private reply(text: string): Response {
    const { events, record, choice, hold } = this.plans.shift()!
    const id = `turn-${this.records.length + 1}`
    const reply = events.map(([name, data]) => (name === 'text' ? (data as { text: string }).text : '')).join('')
    const unlocked = events.find(([name]) => name === 'hint')
    if (unlocked) this.hints += 1
    this.turns.push({ id, text, reply, hint: unlocked?.[1] ?? null, fresh_problem: null })
    this.records.push({
      turn_id: id,
      allowed: ['ask', 'explain', 'unlock_hint'],
      choice: { action: 'ask', mistake: null, unlisted_mistake: null, problem: null, ...choice },
      fell_back: false,
      calls: [aiCall({ job: 'tutor_decide', model: 'decider-model', answer: '{"action": "ask"}' }), aiCall()],
      reply,
      stopped: false,
      failed: false,
      ...record,
    })
    const written = events.map(([name, data]) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`).join('')
    const bytes = new TextEncoder().encode(written)
    const middle = Math.floor(bytes.length / 2) // networks split data anywhere
    const body = new ReadableStream({
      async start(controller) {
        controller.enqueue(bytes.slice(0, middle))
        await hold
        controller.enqueue(bytes.slice(middle))
        controller.close()
      },
    })
    return new Response(body, { headers: { 'content-type': 'text/event-stream' } })
  }
}

export const hint = (number: number) => ({
  number,
  text: `Words of Hint ${number}.`,
  image: number === 2 ? { link: '/v1/images/hint', alt: 'A push' } : null,
})
export const said = (text: string): Event => ['text', { text }]
export const done = (left = 59): Event => ['done', { id: 'turn', assisted: true, replies: { limit: 60, left } }]
