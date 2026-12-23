/**
 * A stand-in for the backend, at the network. It follows backend/app/api/reviews.py, staff.py and auth.py.
 * The end-to-end test in e2e/ runs the same path against the real backend, so a wrong guess here shows up there.
 */
import { vi } from 'vitest'

export const ME = 'a1111111-1111-4111-8111-111111111111'
export const AUTHOR = 'b2222222-2222-4222-8222-222222222222'
export const SESSION_TOKEN = 'session-token-from-the-backend'
export const GOOGLE_CREDENTIAL = 'credential-from-google'
/** Python sends microseconds. A JavaScript Date drops the last three digits, and then the backend refuses. */
export const UPDATED_AT = '2026-12-18T14:03:23.123456Z'

export type Role = 'author' | 'approver' | 'admin'
type Kind = 'concepts' | 'problems'
type Content = Record<string, unknown>

export type Draft = {
  id: string
  code: string
  concept: string
  content_set: string
  version: number
  status: string
  updated_at: string
  contributors: string[]
  content: Content
  image_links: Record<string, string>
  reviews: unknown[]
}

export type Call = { method: string; path: string; query: URLSearchParams; body: unknown }

const CONCEPT_CODE = 'PHY.TST.TORQUE_LEVER'

function draft(id: string, code: string, content: Content, changes: Partial<Draft> = {}): Draft {
  return {
    id,
    code,
    concept: CONCEPT_CODE,
    content_set: 'starter',
    version: 1,
    status: 'draft',
    updated_at: UPDATED_AT,
    contributors: [AUTHOR],
    content,
    image_links: {},
    reviews: [],
    ...changes,
  }
}

export function concept(changes: Partial<Draft> = {}): Draft {
  return draft(
    'c0000000-0000-4000-8000-000000000001',
    CONCEPT_CODE,
    {
      concept: CONCEPT_CODE,
      name: 'Lever arm',
      subject: 'Physics',
      unit: 'Mechanics',
      chapter: 'Test chapter',
      prerequisites: ['PHY.TST.FORCE'],
      misconceptions: [
        { code: 'FULL_FORCE', label: 'Uses the full force' },
        { code: 'SIN_COS_SWAP', label: 'Uses $\\cos\\theta$ where $\\sin\\theta$ is needed' },
      ],
    },
    changes,
  )
}

const SHARED = {
  concept: CONCEPT_CODE,
  also_tests: [],
  difficulty: 2,
  source: 'original',
  source_ref: '',
  estimated_minutes: 3,
  images: [],
  solution_steps: [
    { text: 'Only the perpendicular part turns the lever.', latex: 'F_\\perp = 5\\,\\text{N}', image: null },
    { text: '', latex: '\\tau = 2.5\\,\\text{N m}', image: null },
  ],
  hints: {
    nudge: 'If you pushed along the lever, would it turn?',
    principle: 'Only the perpendicular part of the force counts.',
    guided_step: 'Work out $10\\sin 30^\\circ$ first.',
    walkthrough: 'Multiply the perpendicular part by the lever arm.',
  },
  alternate_explanations: [
    { style: 'analogy', text: 'Push a door along its face and it will not swing.', image: null },
  ],
}

export function numericProblem(changes: Partial<Draft> = {}, content: Content = {}): Draft {
  const code = 'PHY-TST-TORQUE_LEVER-0001'
  return draft(
    'd0000000-0000-4000-8000-000000000001',
    code,
    {
      ...SHARED,
      id: code,
      type: 'numeric',
      stem: 'A force of $10\\,\\text{N}$ acts on a lever. Find the torque.',
      answer: { value: 2.5, unit: 'N m', tolerance: 0.01 },
      misconceptions: [
        { code: 'FULL_FORCE', wrong_answer: 5, feedback: 'Which part of the force turns the lever?' },
      ],
      ...content,
    },
    changes,
  )
}

export function choiceProblem(changes: Partial<Draft> = {}): Draft {
  const code = 'PHY-TST-TORQUE_LEVER-0003'
  return draft(
    'd0000000-0000-4000-8000-000000000003',
    code,
    {
      ...SHARED,
      id: code,
      type: 'mcq_multi',
      stem: 'At which angles is the torque not zero?',
      options: [
        { key: 'A', text: '$0^\\circ$', image: null },
        { key: 'B', text: '$30^\\circ$', image: null },
        { key: 'C', text: '$180^\\circ$', image: null },
        { key: 'D', text: '$90^\\circ$', image: null },
      ],
      answer: { keys: ['B', 'D'] },
      misconceptions: [
        { code: 'SIN_COS_SWAP', wrong_answer: ['A', 'C'], feedback: 'Try $\\sin\\theta$ at each angle.' },
      ],
    },
    changes,
  )
}

/** An image in every place that can have one. */
export function illustratedProblem(): Draft {
  const image = (name: string) => ({ file: `${name}.svg`, alt: `What the ${name} image shows` })
  const problem = choiceProblem()
  const { options, hints } = problem.content as { options: object[]; hints: { nudge: string } }
  problem.content = {
    ...problem.content,
    images: [{ ...image('question'), placement: 'stem' }],
    options: options.map((option, n) => (n === 1 ? { ...option, image: image('option') } : option)),
    solution_steps: [{ text: 'Split the force.', latex: '', image: image('step') }],
    hints: { ...hints, nudge: { text: hints.nudge, image: image('hint') } },
    alternate_explanations: [{ style: 'analogy', text: 'Push a door.', image: image('explanation') }],
  }
  problem.image_links = linksTo('first')
  return problem
}

export const linksTo = (signature: string) =>
  Object.fromEntries(
    ['question', 'option', 'step', 'hint', 'explanation'].map((name) => [
      `${name}.svg`,
      `/v1/images/${name}?signature=${signature}`,
    ]),
  )

type Options = {
  roles?: Role[] // none means the person isn't staff
  concepts?: Draft[]
  problems?: Draft[]
  pageSize?: number
}

export class Backend {
  readonly calls: Call[] = []
  private readonly drafts: Record<Kind, Draft[]>
  private readonly roles: Role[]
  private readonly pageSize: number
  private readonly refusals: { method: string; path: RegExp; status: number; message: string }[] = []

  constructor({ roles = ['approver'], concepts = [], problems = [], pageSize = 50 }: Options) {
    this.roles = roles
    this.drafts = { concepts, problems }
    this.pageSize = pageSize
    vi.stubGlobal('fetch', this.fetch)
  }

  /** Refuse the next matching request. */
  refuse(method: string, path: RegExp, status: number, message: string) {
    this.refusals.push({ method, path, status, message })
  }

  /** Someone else changes a draft while it is open. */
  replace(kind: Kind, changed: Draft) {
    this.drafts[kind] = this.drafts[kind].map((each) => (each.id === changed.id ? changed : each))
  }

  sent(method: string, path: RegExp): Call[] {
    return this.calls.filter((call) => call.method === method && path.test(call.path))
  }

  private readonly fetch = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const request = new Request(new URL(String(input), 'http://localhost'), init)
    const { pathname: path, searchParams: query } = new URL(request.url)
    const text = await request.text()
    const body = text ? JSON.parse(text) : undefined
    this.calls.push({ method: request.method, path, query, body })

    const refusal = this.refusals.findIndex((each) => each.method === request.method && each.path.test(path))
    if (refusal >= 0) {
      const [{ status, message }] = this.refusals.splice(refusal, 1)
      return error(status, message)
    }
    if (request.method === 'POST' && path === '/v1/auth/google') {
      return body.id_token === GOOGLE_CREDENTIAL
        ? json({ session_token: SESSION_TOKEN, expires_at: '2027-01-17T00:00:00Z' })
        : error(401, 'Google sign-in failed. Please try again.')
    }
    if (request.headers.get('Authorization') !== `Bearer ${SESSION_TOKEN}`) return error(401, 'Please sign in.')
    return this.answer(request.method, path, query, body)
  }

  private answer(method: string, path: string, query: URLSearchParams, body: any): Response {
    if (path === '/v1/auth/sign-out') return new Response(null, { status: 204 })
    if (path === '/v1/me') {
      return json({
        id: ME,
        name: 'Meera Approver',
        email: 'meera@example.com',
        date_of_birth: null,
        next_step: 'give_date_of_birth', // staff get one too, and the screen must ignore it
      })
    }
    if (path === '/v1/staff/me') {
      return this.roles.length ? json({ roles: this.roles }) : error(403, "You don't have access to this.")
    }

    const match = /^\/v1\/staff\/content\/(concepts|problems)(?:\/([^/]+))?(?:\/(approve|reject))?$/.exec(path)
    if (!match) return error(404, 'Not found.')
    const [, kind, id, decision] = match as unknown as [string, Kind, string?, string?]
    const needed: Role[] = decision ? ['approver'] : ['author', 'approver']
    if (!needed.some((role) => this.roles.includes(role))) return error(403, "You don't have access to this.")

    if (!id) return this.list(kind, query)
    const found = this.drafts[kind].find((each) => each.id === id)
    if (!found) return error(404, 'Content not found.')
    if (method === 'GET') return json(found)
    if (body.updated_at !== found.updated_at) {
      return error(409, 'This has changed since you opened it. Please look at it again.')
    }
    if (method === 'PUT') {
      const saved = {
        ...found,
        content: body.content,
        updated_at: '2026-12-18T15:00:00.654321Z',
        contributors: [...new Set([...found.contributors, ME])],
      }
      this.replace(kind, saved)
      return json(saved)
    }
    if (decision === 'approve' && found.contributors.includes(ME)) {
      return error(403, 'You worked on this, so someone else must approve it.')
    }
    found.status = decision === 'approve' ? 'approved' : 'rejected'
    return new Response(null, { status: 204 })
  }

  private list(kind: Kind, query: URLSearchParams): Response {
    const waiting = this.drafts[kind].filter((each) => each.status === (query.get('status') ?? 'draft'))
    const start = query.has('after') ? waiting.findIndex((each) => each.id === query.get('after')) + 1 : 0
    const items = waiting.slice(start, start + this.pageSize)
    const more = start + this.pageSize < waiting.length
    return json({
      items: items.map(({ contributors: _c, content: _t, image_links: _i, reviews: _r, ...summary }) => summary),
      next: more ? items[items.length - 1].id : null,
    })
  }
}

function json(body: unknown, status = 200): Response {
  return Response.json(body, { status })
}

function error(status: number, message: string): Response {
  return json({ code: 'refused', message, request_id: 'request-1' }, status)
}
