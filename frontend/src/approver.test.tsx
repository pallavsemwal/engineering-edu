// @vitest-environment jsdom
/** The approver screen as staff use it. Only the network and Google's button are stand-ins. */
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import {
  Backend,
  choiceProblem,
  concept,
  type Draft,
  GOOGLE_CREDENTIAL,
  illustratedProblem,
  linksTo,
  ME,
  numericProblem,
  SESSION_TOKEN,
  UPDATED_AT,
} from './test/backend'
import { fakeGoogle } from './test/google'

const PROBLEM = 'PHY-TST-TORQUE_LEVER-0001'
const CONCEPT = 'PHY.TST.TORQUE_LEVER'
const user = userEvent.setup()

beforeEach(() => fakeGoogle())
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
})

async function signIn() {
  render(<App />)
  await user.click(await screen.findByRole('button', { name: 'Sign in with Google' }))
}

const click = async (name: string | RegExp) => user.click(await screen.findByRole('button', { name }))
const region = (name: string) => screen.findByRole('region', { name })
const queue = () => screen.findByRole('list', { name: 'Waiting for review' })

/** Every piece of maths KaTeX managed to show, as the LaTeX it came from. */
const maths = (element: HTMLElement) =>
  [...element.querySelectorAll('.katex annotation')].map((each) => each.textContent)

async function openProblem(problem: Draft = numericProblem(), roles?: ('author' | 'approver')[]) {
  const backend = new Backend({ problems: [problem], roles })
  await signIn()
  await click('Problems')
  await click(new RegExp(problem.code))
  await screen.findByRole('heading', { name: problem.code })
  return backend
}

describe('signing in', () => {
  it('shows nothing from the backend until staff sign in', async () => {
    const backend = new Backend({ concepts: [concept()] })
    render(<App />)
    await screen.findByRole('button', { name: 'Sign in with Google' })
    expect(backend.calls).toEqual([])
  })

  it('exchanges the Google credential for a session and opens the queue', async () => {
    const backend = new Backend({ concepts: [concept()] })
    await signIn()
    await queue()
    expect(backend.sent('POST', /auth\/google$/)[0].body).toEqual({ id_token: GOOGLE_CREDENTIAL })
  })

  it('keeps the session out of browser storage and the address', async () => {
    new Backend({ concepts: [concept()] })
    await signIn()
    await queue()
    const stored = JSON.stringify([{ ...localStorage }, { ...sessionStorage }, document.cookie, location.href])
    expect(stored).not.toContain(SESSION_TOKEN)
  })

  it('explains a failed sign-in and lets them try again', async () => {
    fakeGoogle('a credential Google did not sign')
    new Backend({})
    await signIn()
    expect((await screen.findByRole('alert')).textContent).toContain('Google sign-in failed. Please try again.')
    expect(screen.getByRole('button', { name: 'Sign in with Google' })).toBeTruthy()
  })

  it.each([
    ['no staff role', []],
    ['only the admin role, which gives no access to content', ['admin' as const]],
  ])('turns away someone with %s, without asking for content', async (_, roles) => {
    const backend = new Backend({ roles, concepts: [concept()] })
    await signIn()
    expect(await screen.findByText(/you don.t have access/i)).toBeTruthy()
    expect(backend.sent('GET', /staff\/content/)).toEqual([])
  })

  it('offers another try when it cannot tell whether they are staff', async () => {
    const backend = new Backend({ concepts: [concept()] })
    backend.refuse('GET', /staff\/me$/, 500, 'Something went wrong on our side.')
    await signIn()
    expect((await screen.findByRole('alert')).textContent).toContain('Something went wrong on our side.')
    await click('Try again')
    expect(await queue()).toBeTruthy()
  })

  it("loads Google's button from Google", async () => {
    new Backend({ concepts: [concept()] })
    vi.stubGlobal('google', undefined)
    render(<App />)
    const script = document.querySelector<HTMLScriptElement>('script[src="https://accounts.google.com/gsi/client"]')!
    fakeGoogle()
    script.dispatchEvent(new Event('load'))
    expect(await screen.findByRole('button', { name: 'Sign in with Google' })).toBeTruthy()
  })

  it("says so when Google's button can't load", async () => {
    new Backend({})
    vi.stubGlobal('google', undefined)
    render(<App />)
    document.querySelector('script[src="https://accounts.google.com/gsi/client"]')!.dispatchEvent(new Event('error'))
    expect((await screen.findByRole('alert')).textContent).toMatch(/google sign-in can.t be loaded/i)
  })

  it('goes back to sign-in when the session ends', async () => {
    const backend = new Backend({ concepts: [concept()] })
    await signIn()
    await queue()
    backend.refuse('GET', /staff\/content/, 401, 'Please sign in.')
    await click('Problems')
    expect(await screen.findByRole('button', { name: 'Sign in with Google' })).toBeTruthy()
  })

  it('ends the session on the backend when they sign out', async () => {
    const backend = new Backend({ concepts: [concept()] })
    await signIn()
    await click('Sign out')
    expect(await screen.findByRole('button', { name: 'Sign in with Google' })).toBeTruthy()
    expect(backend.sent('POST', /auth\/sign-out$/)).toHaveLength(1)
  })
})

describe('the queue', () => {
  it('starts with Concepts, because they must be approved before their Problems', async () => {
    new Backend({ concepts: [concept()], problems: [numericProblem()] })
    await signIn()
    expect(within(await queue()).getByRole('button', { name: new RegExp(CONCEPT) })).toBeTruthy()
    await click('Problems')
    expect(await screen.findByRole('button', { name: new RegExp(PROBLEM) })).toBeTruthy()
    expect((await queue()).textContent).toContain('starter')
  })

  it('shows one page at a time', async () => {
    const problems = ['1', '2', '3'].map((n) =>
      numericProblem({ id: `d0000000-0000-4000-8000-00000000000${n}`, code: `PHY-TST-TORQUE_LEVER-000${n}` }),
    )
    const backend = new Backend({ problems, pageSize: 2 })
    await signIn()
    await click('Problems')
    await screen.findByRole('button', { name: /0002/ })
    expect(screen.queryByRole('button', { name: /0003/ })).toBeNull()

    await click('Show more')

    expect(await screen.findByRole('button', { name: /0003/ })).toBeTruthy()
    expect(within(await queue()).getAllByRole('listitem')).toHaveLength(3)
    expect(screen.queryByRole('button', { name: 'Show more' })).toBeNull()
    expect(backend.sent('GET', /content\/problems$/).at(-1)?.query.get('after')).toBe(problems[1].id)
  })

  it('says when nothing is waiting', async () => {
    new Backend({})
    await signIn()
    expect(await screen.findByText('Nothing is waiting for review.')).toBeTruthy()
  })

  it('offers another try when the backend fails', async () => {
    const backend = new Backend({ concepts: [concept()] })
    backend.refuse('GET', /content\/concepts$/, 500, 'Something went wrong on our side.')
    await signIn()
    expect((await screen.findByRole('alert')).textContent).toContain('Something went wrong on our side.')
    await click('Try again')
    expect(await queue()).toBeTruthy()
    expect(screen.queryByRole('alert')).toBeNull()
  })
})

describe('reading a draft', () => {
  it('shows a numerical Problem in full, with its maths rendered', async () => {
    await openProblem()

    const question = await region('Question')
    expect(question.textContent).toContain('acts on a lever. Find the torque.')
    expect(maths(question)).toEqual(['10\\,\\text{N}'])
    expect(question.textContent).not.toContain('$')

    const answer = (await region('Answer')).textContent
    for (const part of ['2.5', 'N m', '0.01']) expect(answer).toContain(part)

    const solution = await region('Solution')
    expect(solution.textContent).toContain('Only the perpendicular part turns the lever.')
    expect(maths(solution)).toEqual(['F_\\perp = 5\\,\\text{N}', '\\tau = 2.5\\,\\text{N m}'])

    const hints = within(await region('Hints')).getAllByRole('listitem')
    expect(hints).toHaveLength(4)
    expect(hints[0].textContent).toContain('would it turn?')
    expect(maths(hints[2])).toEqual(['10\\sin 30^\\circ'])
    expect(hints[3].textContent).toContain('Multiply the perpendicular part')

    const mistakes = (await region('Likely Mistakes')).textContent
    for (const part of ['FULL_FORCE', '5', 'Which part of the force']) expect(mistakes).toContain(part)

    expect((await region('Other explanations')).textContent).toContain('Push a door along its face')
  })

  it('shows every option of a multiple-correct Problem and marks the right ones', async () => {
    await openProblem(choiceProblem())
    const options = within(await region('Options')).getAllByRole('listitem')
    expect(options.map((option) => maths(option)[0])).toEqual([
      '0^\\circ',
      '30^\\circ',
      '180^\\circ',
      '90^\\circ',
    ])
    expect(options.map((option) => within(option).queryByText('Right answer') !== null)).toEqual([
      false,
      true,
      false,
      true,
    ])
    expect((await region('Likely Mistakes')).textContent).toContain('A, C')
  })

  it('shows a dash where a Concept has no Unit or prerequisites', async () => {
    const draft = concept()
    new Backend({ concepts: [{ ...draft, content: { ...draft.content, unit: null, prerequisites: [] } }] })
    await signIn()
    await click(new RegExp(CONCEPT))
    expect((await region('Concept')).textContent).toMatch(/Unit—.*Prerequisites—/)
  })

  it('goes back to the queue without deciding', async () => {
    const backend = await openProblem()
    await click('Back to the queue')
    expect(await queue()).toBeTruthy()
    expect(backend.sent('POST', /content/)).toEqual([])
  })

  it('offers another try when a draft cannot be opened', async () => {
    const backend = new Backend({ concepts: [concept()] })
    await signIn()
    await queue()
    backend.refuse('GET', /content\/concepts\/.+/, 500, 'Something went wrong on our side.')
    await click(new RegExp(CONCEPT))
    expect((await screen.findByRole('alert')).textContent).toContain('Something went wrong on our side.')
    await click('Try again')
    expect(await region('Concept')).toBeTruthy()
  })

  it('shows a Concept with its place, prerequisites and Likely Mistakes', async () => {
    new Backend({ concepts: [concept()] })
    await signIn()
    await click(new RegExp(CONCEPT))
    const about = (await region('Concept')).textContent
    for (const part of ['Lever arm', 'Physics', 'Mechanics', 'Test chapter', 'PHY.TST.FORCE']) {
      expect(about).toContain(part)
    }
    const mistakes = await region('Likely Mistakes')
    expect(mistakes.textContent).toContain('Uses the full force')
    expect(maths(mistakes)).toEqual(['\\cos\\theta', '\\sin\\theta'])
  })

  it('marks broken maths where it is, and warns at the top', async () => {
    await openProblem(numericProblem({}, { stem: 'Good $x^2$, then broken $\\fracc{1}{2}$ here.' }))
    const question = await region('Question')
    expect(within(question).getByText(/broken maths/i).textContent).toContain('\\fracc{1}{2}')
    expect(maths(question)).toEqual(['x^2'])
    expect(question.textContent).toContain('here.')
    expect((await screen.findByRole('alert')).textContent).toMatch(/maths.*can.t be shown/i)
  })

  it('does not warn when all the maths works', async () => {
    await openProblem()
    await region('Question')
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('treats HTML in content as text', async () => {
    await openProblem(numericProblem({}, { stem: '<img src="x" onerror="alert(1)"> Find $x$.' }))
    const question = await region('Question')
    expect(question.querySelector('img')).toBeNull()
    expect(question.textContent).toContain('<img src="x" onerror="alert(1)">')
  })
})

describe('deciding', () => {
  it('approves exactly what was shown and takes it off the queue', async () => {
    const backend = await openProblem()
    await click('Approve')
    expect(await screen.findByText('Nothing is waiting for review.')).toBeTruthy()
    // The full text of updated_at. A shortened one is refused.
    expect(backend.sent('POST', /\/approve$/)[0].body).toEqual({ updated_at: UPDATED_AT })
  })

  it('rejects with a note', async () => {
    const backend = await openProblem()
    await user.type(screen.getByRole('textbox', { name: 'Note for the author' }), 'The unit is wrong.')
    await click('Reject')
    expect(await screen.findByText('Nothing is waiting for review.')).toBeTruthy()
    expect(backend.sent('POST', /\/reject$/)[0].body).toEqual({
      updated_at: UPDATED_AT,
      note: 'The unit is wrong.',
    })
  })

  it('asks for a note before rejecting', async () => {
    const backend = await openProblem()
    await user.type(screen.getByRole('textbox', { name: 'Note for the author' }), '   ')
    await click('Reject')
    expect((await screen.findByRole('alert')).textContent).toMatch(/note/i)
    expect(backend.sent('POST', /\/reject$/)).toEqual([])
  })

  it('does not offer approval to someone who worked on the draft', async () => {
    await openProblem(numericProblem({ contributors: [ME] }))
    expect(await screen.findByText(/you worked on this, so someone else must approve it/i)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Reject' })).toBeTruthy()
  })

  it('lets an author read and edit, but not decide', async () => {
    await openProblem(numericProblem(), ['author'])
    expect(await screen.findByRole('button', { name: 'Edit' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Reject' })).toBeNull()
  })

  it('shows why the backend refused, and stays on the draft', async () => {
    const backend = await openProblem()
    backend.refuse('POST', /\/approve$/, 409, 'Approve the Concept first, in the same Content Set.')
    await click('Approve')
    expect((await screen.findByRole('alert')).textContent).toContain('Approve the Concept first')
    expect(screen.getByRole('heading', { name: PROBLEM })).toBeTruthy()
  })

  it('makes them look again when the draft changed after they opened it', async () => {
    const backend = await openProblem()
    const newer = '2026-12-18T16:00:00.000001Z'
    backend.replace('problems', numericProblem({ updated_at: newer }, { stem: 'A changed question.' }))
    await click('Approve')
    expect((await screen.findByRole('alert')).textContent).toContain('changed since you opened it')

    await click('Load the latest')

    await waitFor(async () => expect((await region('Question')).textContent).toContain('A changed question.'))
    await click('Approve')
    await screen.findByText('Nothing is waiting for review.')
    expect(backend.sent('POST', /\/approve$/).at(-1)?.body).toEqual({ updated_at: newer })
  })
})

describe('images', () => {
  const PLACES = [
    ['Question', 'question'],
    ['Options', 'option'],
    ['Solution', 'step'],
    ['Hints', 'hint'],
    ['Other explanations', 'explanation'],
  ]
  const imageIn = async (place: string) => within(await region(place)).findByRole<HTMLImageElement>('img')

  it.each(PLACES)('shows the one in %s, with its alt text to check', async (place, name) => {
    await openProblem(illustratedProblem())
    const image = await imageIn(place)
    expect(image.getAttribute('src')).toBe(`/v1/images/${name}?signature=first`)
    expect(image.alt).toBe(`What the ${name} image shows`)
    // Students with a screen reader get only these words, so the Approver must see them too.
    expect(within(await region(place)).getByText(new RegExp(`What the ${name} image shows`))).toBeTruthy()
  })

  it('still shows the words of a Hint that has an image', async () => {
    await openProblem(illustratedProblem())
    expect((await region('Hints')).textContent).toContain('If you pushed along the lever, would it turn?')
  })

  it('says so when an image cannot be shown, and gets new links', async () => {
    const backend = await openProblem(illustratedProblem())
    backend.replace('problems', { ...illustratedProblem(), image_links: linksTo('second') })

    fireEvent.error(await imageIn('Question'))
    expect((await screen.findByRole('alert')).textContent).toMatch(/image can.t be shown/i)
    await click('Load it again')

    await waitFor(async () =>
      expect((await imageIn('Question')).getAttribute('src')).toBe('/v1/images/question?signature=second'),
    )
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('says so when an image was never uploaded', async () => {
    await openProblem({ ...illustratedProblem(), image_links: {} })
    expect((await region('Question')).textContent).toMatch(/question\.svg.*never uploaded/i)
    expect(screen.queryByRole('img')).toBeNull()
  })

  it('lets them correct the alt text and a Hint, and keeps every image', async () => {
    const original = illustratedProblem()
    const backend = await openProblem(illustratedProblem())
    await click('Edit')
    for (const [name, value] of [
      ['Alt text for question.svg', 'A 10 N force on a lever'],
      ['Alt text for hint.svg', 'A push along the lever'],
      ['Hint 1', 'Think about direction.'],
    ]) {
      const field = await screen.findByRole('textbox', { name })
      await user.clear(field)
      await user.type(field, value)
    }
    await click('Save changes')
    await region('Question')

    const { content } = original as { content: any }
    expect(backend.sent('PUT', /content\/problems\//)[0].body).toEqual({
      updated_at: UPDATED_AT,
      content: {
        ...content,
        images: [{ file: 'question.svg', alt: 'A 10 N force on a lever', placement: 'stem' }],
        hints: {
          ...content.hints,
          nudge: {
            text: 'Think about direction.',
            image: { file: 'hint.svg', alt: 'A push along the lever' },
          },
        },
      },
    })
  })
})

describe('editing', () => {
  const retype = async (name: string, value: string) => {
    const field = await screen.findByRole('textbox', { name })
    await user.clear(field)
    // paste, because type() gives { and [ a special meaning
    await user.click(field)
    await user.paste(value)
  }

  it('saves the whole draft with only the changed parts different', async () => {
    const original = numericProblem()
    const backend = await openProblem(numericProblem())
    await click('Edit')
    await retype('Question', 'A force of $20\\,\\text{N}$ acts. Find the torque.')
    await retype('Answer', '5')
    await retype('Hint 1', 'Think about direction.')
    await retype('Feedback for FULL_FORCE', 'Which part turns it?')
    await click('Save changes')

    expect(maths(await region('Question'))).toEqual(['20\\,\\text{N}'])
    const { stem: _, ...rest } = original.content
    expect(backend.sent('PUT', /content\/problems\//)[0].body).toEqual({
      updated_at: UPDATED_AT,
      content: {
        ...rest,
        stem: 'A force of $20\\,\\text{N}$ acts. Find the torque.',
        answer: { value: 5, unit: 'N m', tolerance: 0.01 },
        hints: { ...(rest.hints as object), nudge: 'Think about direction.' },
        misconceptions: [{ code: 'FULL_FORCE', wrong_answer: 5, feedback: 'Which part turns it?' }],
      },
    })
  })

  it('changes the options and which ones are right', async () => {
    const backend = await openProblem(choiceProblem())
    await click('Edit')
    await retype('Option A', '$10^\\circ$')
    await user.click(screen.getByRole('checkbox', { name: 'A is right' }))
    await click('Save changes')
    await region('Question')
    const sent = backend.sent('PUT', /content\/problems\//)[0].body as { content: any }
    expect(sent.content.options[0]).toEqual({ key: 'A', text: '$10^\\circ$', image: null })
    expect(sent.content.answer).toEqual({ keys: ['A', 'B', 'D'] })
  })

  it('changes every other part of a Problem', async () => {
    const backend = await openProblem()
    await click('Edit')
    await retype('Difficulty, from 1 to 5', '4')
    await retype('Minutes to solve', '2.5')
    await retype('Unit', 'N cm')
    await retype('Tolerance', '0.5')
    await retype('Step 1 text', 'New step.')
    await retype('Step 2 maths', '\\tau = 250')
    await retype('Hint 4', 'New walkthrough.')
    await retype('Wrong answer for FULL_FORCE', '-7')
    await retype('Explanation 1', 'New analogy.')
    await click('Save changes')
    await region('Question')
    const { content } = backend.sent('PUT', /content\/problems\//)[0].body as { content: any }
    expect(content).toMatchObject({
      difficulty: 4,
      estimated_minutes: 2.5,
      answer: { value: 2.5, unit: 'N cm', tolerance: 0.5 },
      solution_steps: [{ text: 'New step.' }, { latex: '\\tau = 250' }],
      hints: { walkthrough: 'New walkthrough.' },
      misconceptions: [{ wrong_answer: -7 }],
      alternate_explanations: [{ style: 'analogy', text: 'New analogy.' }],
    })
  })

  it('changes which wrong options a Likely Mistake is about', async () => {
    const backend = await openProblem(choiceProblem())
    await click('Edit')
    await retype('Wrong answer for SIN_COS_SWAP', 'a, D')
    await click('Save changes')
    await region('Question')
    const { content } = backend.sent('PUT', /content\/problems\//)[0].body as { content: any }
    expect(content.misconceptions[0].wrong_answer).toEqual(['A', 'D'])
  })

  it('edits a Concept', async () => {
    const backend = new Backend({ concepts: [concept()] })
    await signIn()
    await click(new RegExp(CONCEPT))
    await click('Edit')
    await retype('Name', 'Lever arm and angle')
    await retype('Label for FULL_FORCE', 'Forgets the angle')
    await click('Save changes')
    await waitFor(async () => expect((await region('Concept')).textContent).toContain('Lever arm and angle'))
    const sent = backend.sent('PUT', /content\/concepts\//)[0].body as { content: object }
    const [first, second] = concept().content.misconceptions as object[]
    expect(sent.content).toEqual({
      ...concept().content,
      name: 'Lever arm and angle',
      misconceptions: [{ ...first, label: 'Forgets the angle' }, second],
    })
  })

  it('means someone else must approve it', async () => {
    await openProblem()
    await click('Edit')
    await retype('Question', 'A new question.')
    await click('Save changes')
    expect(await screen.findByText(/someone else must approve it/i)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull()
  })

  it('shows what is wrong and keeps what they typed', async () => {
    const backend = await openProblem()
    backend.refuse('PUT', /content\/problems\//, 422, 'stem: The { and } in this maths don’t match.')
    await click('Edit')
    await retype('Question', 'Find $\\frac{1}{2$.')
    await click('Save changes')
    expect((await screen.findByRole('alert')).textContent).toContain('in this maths')
    expect(screen.getByRole<HTMLTextAreaElement>('textbox', { name: 'Question' }).value).toBe('Find $\\frac{1}{2$.')
  })

  it.each([
    ['Answer', 'two'],
    ['Answer', ' '],
    ['Tolerance', '1%'],
    ['Wrong answer for FULL_FORCE', 'x'],
  ])('refuses %s when it is "%s" instead of a number, without sending it', async (name, value) => {
    const backend = await openProblem()
    await click('Edit')
    await retype(name, value)
    await click('Save changes')
    expect((await screen.findByRole('alert')).textContent).toMatch(new RegExp(`${name}.*number`))
    expect(backend.sent('PUT', /./)).toEqual([])
  })

  it('can be cancelled without saving', async () => {
    const backend = await openProblem()
    await click('Edit')
    await retype('Question', 'Never mind.')
    await click('Cancel')
    expect((await region('Question')).textContent).toContain('Find the torque.')
    expect(backend.sent('PUT', /./)).toEqual([])
  })
})
