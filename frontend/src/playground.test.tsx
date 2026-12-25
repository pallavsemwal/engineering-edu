// @vitest-environment jsdom
/** The tutor playground as a developer uses it. Only the network is a stand-in. */
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { Backend, concept } from './test/backend'
import { fakeGoogle } from './test/google'
import { aiCall, CHOICE, done, hint, MULTI, NUMERIC, OPENING, said, TutorBackend } from './test/tutor'

const user = userEvent.setup()
const STUCK = 'I multiplied the whole force by the length.'

beforeEach(() => fakeGoogle())
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
})

const click = async (name: string | RegExp) => user.click(await screen.findByRole('button', { name }))
const region = (name: string) => screen.findByRole('region', { name })
const choose = async (label: string, option: string | RegExp) => {
  const list = await screen.findByRole('combobox', { name: label })
  await user.selectOptions(list, await within(list).findByRole('option', { name: option }))
}

async function enter() {
  render(<App />)
  await click('Open the tutor playground')
}

async function openProblem(code = NUMERIC, backend = new TutorBackend()) {
  await enter()
  await choose('Problem', new RegExp(code))
  await click('Open')
  await screen.findByText(OPENING)
  return backend
}

async function say(text = STUCK) {
  await user.type(screen.getByRole('textbox', { name: 'Message as the student' }), text)
  await click('Send')
  await waitFor(() => expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Send' }).disabled).toBe(false))
}

describe('getting in', () => {
  it('needs no sign-in, and uses a made-up student', async () => {
    const backend = await openProblem()
    expect(backend.calls('POST', /\/dev\/tutor\/students$/)).toHaveLength(1)
    expect(backend.calls('POST', /\/v1\/student\/attempts$/)[0]).toMatchObject({
      token: 'Bearer student-1',
      body: { problem: NUMERIC },
    })
  })

  it('can be opened by staff, and left again', async () => {
    new Backend({ concepts: [concept()] })
    render(<App />)
    await click('Sign in with Google')
    await screen.findByRole('list', { name: 'Waiting for review' })
    new TutorBackend()
    await click('Tutor')
    expect(await screen.findByRole('combobox', { name: 'Chapter' })).toBeTruthy()

    new Backend({ concepts: [concept()] })
    await click('Leave the playground')
    expect(await screen.findByRole('list', { name: 'Waiting for review' })).toBeTruthy()
  })

  it('is left out of a real build', async () => {
    vi.stubEnv('DEV', false)
    render(<App />)
    await screen.findByRole('button', { name: 'Sign in with Google' })
    expect(screen.queryByRole('button', { name: /playground/ })).toBeNull()
  })

  it('offers another try when the backend is not in development mode or not running', async () => {
    const backend = new TutorBackend()
    backend.refuse('POST', /students/, 'Not found.', 404)
    await enter()
    expect((await screen.findByRole('alert')).textContent).toContain('Not found.')
    await click('Try again')
    expect(await screen.findByRole('combobox', { name: 'Chapter' })).toBeTruthy()
  })

  it('starts again with a new student', async () => {
    const backend = await openProblem()
    await click('New student')
    await waitFor(() => expect(screen.queryByText(OPENING)).toBeNull())
    await click('Open')
    await screen.findByText(OPENING)
    expect(backend.calls('POST', /\/v1\/student\/attempts$/).at(-1)?.token).toBe('Bearer student-2')
  })

  it('says so when a step has no AI model', async () => {
    const backend = new TutorBackend()
    backend.models[0] = { job: 'tutor_decide', provider: 'stand-in', model: '' }
    await enter()
    expect(await screen.findByText(/no AI model is set up for deciding/i)).toBeTruthy()
    cleanup()
    backend.models[1] = { job: 'tutor', provider: 'stand-in', model: '' }
    await enter()
    expect(await screen.findByText(/deciding and writing/i)).toBeTruthy()
  })
})

describe('choosing a Problem', () => {
  it('goes from Chapter to Concept to Problem', async () => {
    const backend = new TutorBackend()
    await enter()
    await choose('Chapter', 'Name of PHY.TWO')
    await screen.findByRole('option', { name: /PHY-TWO-SPIN-0001/ })
    await click('Open')
    await screen.findByText(OPENING)
    expect(backend.calls('POST', /attempts$/)[0].body).toEqual({ problem: 'PHY-TWO-SPIN-0001' })
  })

  it('lists every page', async () => {
    const backend = new TutorBackend()
    backend.pageSize = 1
    await enter()
    expect(await screen.findByRole('option', { name: 'Name of PHY.TWO' })).toBeTruthy()
    expect(await screen.findByRole('option', { name: new RegExp(MULTI) })).toBeTruthy()
  })

  it('says when a Concept has no Problems', async () => {
    new TutorBackend()
    await enter()
    await choose('Concept', 'Name of PHY.TST.EMPTY')
    expect(await screen.findByText('This Concept has no approved Problems.')).toBeTruthy()
  })

  it('loads sample Problems into an empty database', async () => {
    const backend = new TutorBackend()
    backend.catalogue = {}
    await enter()
    expect(await screen.findByText('No approved Problems yet.')).toBeTruthy()
    backend.refuse('POST', /samples/, 'It broke.')
    await click('Load sample Problems')
    expect((await screen.findByRole('alert')).textContent).toBe('It broke.')
    await click('Load sample Problems')
    expect(await screen.findByRole('option', { name: /PHY-PLAYGROUND-TORQUE-0001/ })).toBeTruthy()
  })

  it.each([/chapters$/, /concepts$/, /problems$/])('offers another try when %s fails', async (path) => {
    const backend = new TutorBackend()
    backend.refuse('GET', path, 'It broke.')
    await enter()
    expect((await screen.findByRole('alert')).textContent).toBe('It broke.')
    await click('Try again')
    expect(await screen.findByRole('button', { name: 'Open' })).toBeTruthy()
  })

  it('says why a Problem or its conversation cannot be opened', async () => {
    const backend = new TutorBackend()
    backend.refuse('POST', /attempts$/, 'Problem not found.', 404)
    await enter()
    await click('Open')
    expect((await screen.findByRole('alert')).textContent).toBe('Problem not found.')
    backend.refuse('GET', /messages$/, 'It broke.')
    await click('Open')
    await waitFor(() => expect(screen.getByRole('alert').textContent).toBe('It broke.'))
    await click('Try again')
    expect(await screen.findByText(OPENING)).toBeTruthy()
  })
})

describe('talking to the tutor', () => {
  it('shows the reply as it is written', async () => {
    const backend = await openProblem()
    let finish = () => {}
    const hold = new Promise<void>((resolve) => (finish = resolve))
    backend.plans = [{ events: [said('Which way '), said('does it push at $30^\\circ$?'), done(41)], hold }]
    await user.type(screen.getByRole('textbox', { name: 'Message as the student' }), `${STUCK}{Enter}`)

    const turn = await screen.findByRole('article', { name: 'Turn 1' })
    await waitFor(() => expect(turn.textContent).toContain('Which way'))
    expect(turn.textContent).not.toContain('push')
    expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Send' }).disabled).toBe(true)
    finish()

    await waitFor(() => expect(turn.textContent).toContain('does it push'))
    expect(turn.querySelector('.katex')).toBeTruthy()
    expect(await screen.findByText('41 of 60 replies left today')).toBeTruthy()
    const [message] = backend.calls('POST', /messages$/)
    expect(message.body).toEqual({ request_id: expect.stringMatching(/^[0-9a-f-]{36}$/), text: STUCK })
  })

  it('sends nothing when nothing was typed', async () => {
    const backend = await openProblem()
    await click('Send')
    expect(backend.calls('POST', /messages$/)).toEqual([])
  })

  it('shows a Hint that the tutor unlocks, also in the list of Hints', async () => {
    const backend = await openProblem()
    backend.plans = [{ events: [['hint', hint(1)], said('Try it.'), done()], choice: { action: 'unlock_hint' } }]
    await say()
    expect(screen.getByRole('article', { name: 'Turn 1' }).textContent).toContain('Words of Hint 1.')
    expect((await screen.findByRole('list', { name: 'Opened Hints' })).textContent).toContain('Words of Hint 1.')
  })

  it('opens a Fresh Problem that the tutor offers', async () => {
    const backend = await openProblem()
    backend.plans = [
      {
        events: [['fresh_problem', { code: CHOICE, concept: 'PHY.TST.LEVER' }], said('Try this.'), done()],
        choice: { action: 'offer_fresh_problem', problem: CHOICE },
      },
    ]
    await say()
    expect((await region('Why this reply')).textContent).toContain(CHOICE)
    await click(`Open ${CHOICE}`)
    await waitFor(async () => expect((await region('Problem')).textContent).toContain(CHOICE))
  })

  it('shows what the student is told when a reply fails or is refused', async () => {
    const backend = await openProblem()
    backend.plans = [{ events: [['error', { message: "The tutor can't reply right now." }]], record: { failed: true } }]
    await say()
    expect(screen.getByRole('article', { name: 'Turn 1' }).textContent).toContain("can't reply right now")

    backend.refuse('POST', /messages$/, 'You have used all your replies.', 429)
    await say()
    const second = screen.getByRole('article', { name: 'Turn 2' })
    expect(second.textContent).toContain('You have used all your replies.')
    expect(within(second).queryByRole('button', { name: 'Why this reply?' })).toBeNull()
  })

  it('says so when it cannot load how a reply was made', async () => {
    const backend = await openProblem()
    backend.plans = [{ events: [said('Hello.'), done()] }]
    backend.refuse('GET', /records$/, 'It broke.')
    await say()
    expect(screen.getByRole('article', { name: 'Turn 1' }).textContent).toMatch(/Hello\..*It broke\./)
  })

  it('shows the earlier conversation when the Problem is opened again', async () => {
    const backend = await openProblem()
    backend.plans = [{ events: [said('First.'), done()] }, { events: [said('Second.'), done()] }]
    await say()
    await say()
    await choose('Problem', new RegExp(CHOICE))
    await click('Open')
    await waitFor(async () => expect((await region('Problem')).textContent).toContain(CHOICE))
    const turns = await screen.findAllByRole('article')
    expect(turns.map((turn) => /First|Second/.exec(turn.textContent!)?.[0])).toEqual(['First', 'Second'])
    expect((await region('Why this reply')).textContent).toContain('Ask a question')
  })
})

describe('answers and Hints', () => {
  it('marks a number', async () => {
    const backend = await openProblem()
    expect((await region('Problem')).textContent).toContain('N m')
    expect(screen.getByRole('img', { name: 'A lever' })).toBeTruthy()
    const box = screen.getByRole('textbox', { name: /^Answer/ })
    await user.type(box, '5')
    await click('Submit answer')
    expect((await screen.findByRole('status')).textContent).toBe('Wrong')
    await user.clear(box)
    await user.type(box, '2.5')
    await click('Submit answer')
    await waitFor(async () => expect((await region('Problem')).textContent).toContain('solved, independent'))
    expect(backend.calls('POST', /answers$/).map((each) => each.body.number)).toEqual(['5', '2.5'])
    expect(screen.queryByRole('button', { name: 'Submit answer' })).toBeNull()
  })

  it.each([
    [CHOICE, 'radio', ['B']],
    [MULTI, 'checkbox', ['A', 'B']],
  ] as const)('sends the chosen options of %s', async (code, role, options) => {
    const backend = await openProblem(code)
    const [a, b] = await screen.findAllByRole(role)
    await user.click(a)
    await user.click(b)
    await click('Submit answer')
    await screen.findByRole('status')
    expect(backend.calls('POST', /answers$/)[0].body.options).toEqual(options)
  })

  it('lets go of an option', async () => {
    const backend = await openProblem(MULTI)
    const [a, b] = await screen.findAllByRole('checkbox')
    for (const box of [a, b, a]) await user.click(box)
    await click('Submit answer')
    await screen.findByRole('status')
    expect(backend.calls('POST', /answers$/)[0].body.options).toEqual(['B'])
  })

  it('opens Hints in order, until none is left', async () => {
    await openProblem()
    for (const number of [1, 2, 3, 4]) await click(`Open Hint ${number}`)
    await screen.findByText('Words of Hint 4.')
    expect(screen.getByRole('img', { name: 'A push' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Open Hint/ })).toBeNull()
  })

  it('shows why an answer was refused', async () => {
    const backend = await openProblem()
    backend.refuse('POST', /answers$/, 'The request is not valid.', 422)
    await click('Submit answer')
    expect((await screen.findByRole('alert')).textContent).toBe('The request is not valid.')
  })
})

describe('why this reply', () => {
  const why = async () => (await region('Why this reply')).textContent!

  it('shows what was decided, from what, and what both AIs were told and answered', async () => {
    const backend = await openProblem()
    expect(await why()).toContain('Send a message')
    backend.plans = [{ events: [said('Which way?'), done()], choice: { mistake: 'FULL_FORCE' } }]
    await say()

    const text = await why()
    expect(text).toMatch(/1\. Decide\s*Ask a question/)
    expect(text).toContain('FULL_FORCE')
    expect(text).toContain('Ask a question, Explain an idea, Unlock the next Hint')
    for (const fact of ['decider-model', 'writer-model', '1.2 s', '900 tokens in, 40 out', '₹0.0123']) {
      expect(text).toContain(fact)
    }
    expect(text).toContain('{"action": "ask"}')
    expect(text).toContain('You are a tutor.')
    expect(text).toContain('Student: I am stuck.')
    expect(text).toContain('The answer check let every sentence through.')
  })

  it('says when the answer check stopped the reply', async () => {
    const backend = await openProblem()
    backend.plans = [
      {
        events: [said("I can't say."), done()],
        record: { stopped: true, calls: [aiCall({ job: 'tutor_decide' }), aiCall({ answer: 'It is 2.5.' })] },
      },
    ]
    await say()
    expect(await why()).toContain('The answer check stopped this reply')
    expect(await why()).toContain('It is 2.5.')
    expect(await why()).not.toContain('let every sentence through')
  })

  it('says when the choice was refused, and shows each try', async () => {
    const backend = await openProblem()
    const refused = aiCall({ job: 'tutor_decide', provider: 'stand-in', input_tokens: null, cost_inr: null, answer: '' })
    backend.plans = [{ events: [said('Hm?'), done()], record: { fell_back: true, calls: [refused, refused, aiCall()] } }]
    await say()
    const text = await why()
    expect(text).toContain('fell back to asking a question')
    expect(text).toMatch(/Try 1.*Try 2/)
    expect(text).toContain('stand-in, no real AI')
    expect(text).toContain('(nothing)')
  })

  it('shows a mistake that is not on the list', async () => {
    const backend = await openProblem()
    backend.plans = [{ events: [said('Hm?'), done()], choice: { unlisted_mistake: 'Adds the angle' } }]
    await say()
    expect(await why()).toContain('Adds the angle (not on the list)')
  })

  it('shows where a failed reply got to', async () => {
    const backend = await openProblem()
    const failed = aiCall({ job: 'tutor_decide', error: 'unavailable' })
    backend.plans = [
      { events: [['error', { message: 'Try again.' }]], record: { failed: true, choice: null, calls: [failed] } },
    ]
    await say()
    const text = await why()
    for (const part of ['never got as far as choosing', 'unavailable', 'never got as far as writing', 'This reply failed']) {
      expect(text).toContain(part)
    }
  })

  it('goes back to an earlier reply', async () => {
    const backend = await openProblem()
    backend.plans = [
      { events: [said('One.'), done()], choice: { mistake: 'FIRST_MISTAKE' } },
      { events: [said('Two.'), done()], choice: { mistake: 'SECOND_MISTAKE' } },
    ]
    await say()
    await say()
    expect(await why()).toContain('SECOND_MISTAKE')
    await user.click(screen.getAllByRole('button', { name: 'Why this reply?' })[0])
    expect(await why()).toContain('FIRST_MISTAKE')
  })
})
