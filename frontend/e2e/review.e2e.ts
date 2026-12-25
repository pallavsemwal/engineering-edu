/** The main review path in a real browser, with the real backend. Only Google's own script is a stand-in. */
import { readFileSync } from 'node:fs'
import { expect, type Page, test } from '@playwright/test'

type Person = 'approver' | 'student'

async function signIn(page: Page, person: Person) {
  const credentials = JSON.parse(readFileSync('node_modules/.tmp/e2e-credentials.json', 'utf8'))
  await page.route('https://accounts.google.com/gsi/client', (route) =>
    route.fulfill({
      contentType: 'text/javascript',
      body: `
        var callback
        window.google = { accounts: { id: {
          initialize: (options) => { callback = options.callback },
          renderButton: (parent) => {
            const button = document.createElement('button')
            button.textContent = 'Sign in with Google'
            button.onclick = () => callback({ credential: ${JSON.stringify(credentials[person])} })
            parent.replaceChildren(button)
          },
        } } }`,
    }),
  )
  await page.goto('/')
  await page.getByRole('button', { name: 'Sign in with Google' }).click()
}

test('an Approver approves a Concept, then approves, rejects and edits Problems', async ({ page, request }) => {
  await signIn(page, 'approver')

  await page.getByRole('button', { name: /PHY\.TST\.TORQUE_LEVER/ }).click()
  await expect(page.getByRole('region', { name: 'Concept' })).toContainText('Lever arm')
  await page.getByRole('button', { name: 'Approve', exact: true }).click()
  await expect(page.getByText('Nothing is waiting for review.')).toBeVisible()

  await page.getByRole('button', { name: 'Problems' }).click()
  await page.getByRole('button', { name: /TORQUE_LEVER-0001/ }).click()
  const question = page.getByRole('region', { name: 'Question' })
  await expect(question.locator('.katex')).toHaveCount(3)
  await expect(question.locator('.katex').first()).toBeVisible()
  await expect(question).not.toContainText('$')
  // The browser really loaded and drew the picture, through its short-lived link.
  const image = question.getByRole('img', { name: 'A 10 N force on a lever' })
  await expect(image).toBeVisible()
  await expect.poll(() => image.evaluate((each) => (each as unknown as { naturalWidth: number }).naturalWidth)).toBeGreaterThan(0)
  await page.getByRole('button', { name: 'Approve', exact: true }).click()

  await page.getByRole('button', { name: /TORQUE_LEVER-0002/ }).click()
  await page.getByRole('textbox', { name: 'Note for the author' }).fill('Option B is not an angle.')
  await page.getByRole('button', { name: 'Reject' }).click()

  await expect(page.getByRole('list', { name: 'Waiting for review' }).getByRole('listitem')).toHaveCount(1)

  await page.getByRole('button', { name: /TORQUE_LEVER-0003/ }).click()
  await page.getByRole('button', { name: 'Edit' }).click()
  await page.getByRole('textbox', { name: 'Hint 1' }).fill('Try $\\theta = 0$ first.')
  await page.getByRole('button', { name: 'Save changes' }).click()
  await expect(page.getByRole('region', { name: 'Hints' })).toContainText('first.')
  await expect(page.getByText(/someone else must approve it/)).toBeVisible()

  // What students can see now: the approved Problem only.
  const catalogue = await request.get('/v1/catalogue/concepts/PHY.TST.TORQUE_LEVER/problems')
  const codes = (await catalogue.json()).items.map((item: { code: string }) => item.code)
  expect(codes).toEqual(['PHY-TST-TORQUE_LEVER-0001'])
})

test('someone without a staff role is turned away', async ({ page }) => {
  await signIn(page, 'student')
  await expect(page.getByText(/you don.t have access/i)).toBeVisible()
  await expect(page.getByRole('button', { name: 'Problems' })).toHaveCount(0)
})

// In this file, so that it never runs at the same time as the review: loading samples adds drafts for a moment.
test('a developer tries the tutor on a sample Problem and sees how it replied', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Open the tutor playground' }).click()
  await page.getByRole('button', { name: 'Load sample Problems' }).click()
  await page.getByRole('combobox', { name: 'Chapter' }).selectOption('PHY.PLAYGROUND')
  await expect(page.getByRole('option', { name: /PLAYGROUND-TORQUE-0001/ })).toHaveCount(1)
  await page.getByRole('button', { name: 'Open', exact: true }).click()

  await page.getByRole('textbox', { name: 'Message as the student' }).fill('I got 12.')
  await page.getByRole('button', { name: 'Send' }).click()

  await expect(page.getByRole('article', { name: 'Turn 1' })).toContainText('This is a stand-in reply.')
  const why = page.getByRole('region', { name: 'Why this reply' })
  await expect(why).toContainText('fell back to asking a question') // no AI is set up for this test
  await why.getByText('What the AI was told').first().click()
  await expect(why).toContainText('Student: I got 12.')
})
