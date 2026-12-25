# Using the ProveIt API from a frontend

For anyone building the student, Guardian or staff screens. It covers what you can build today, in the order you'll need it.

The exact fields of every request and response are at `/docs` on a running backend. If this guide and `/docs` disagree,
`/docs` is right.

- [What you can build today](#what-you-can-build-today)
- [Set up](#set-up)
- [Rules for every request](#rules-for-every-request)
- [Signing in](#signing-in)
- [Getting a student ready: `next_step`](#getting-a-student-ready-next_step)
- [Guardian screens](#guardian-screens)
- [The catalogue](#the-catalogue)
- [Solving Problems](#solving-problems)
- [The tutor](#the-tutor)
- [Account settings](#account-settings)
- [Staff screens](#staff-screens)

## What you can build today

| Ready | Not built yet |
| --- | --- |
| Google sign-in and profile | Lessons, progress and revision |
| Date of birth and consent | Payments |
| Guardian approval and withdrawal | |
| Public catalogue of Chapters and Concepts | |
| Free and Premium plans | |
| Solving Problems, with images, Hints and solutions | |
| Talking to the tutor | |
| Deleting an account | Notebook Photos |
| Staff roles, content upload and review, with images | The Guardian's Overview |

Please don't guess addresses or fields for the second column. They'll be added here when they exist.

## Set up

**1. Run the backend.** You need Docker. From the root of this repo:

```bash
docker compose -f infra/docker-compose.yml up --build
```

| Address | What it is |
| --- | --- |
| http://localhost:8000/docs | Every endpoint, which you can try in the browser |
| http://localhost:8000/openapi.json | The same description, for tools |
| http://localhost:8000/dev/sign-in | A small page that signs you in and shows a session token |
| http://localhost:8025 | Every email the backend sends in development |

The database starts empty, so the catalogue shows nothing until staff import and approve content
(see [importing content](content/importing.md)).

**2. Send API calls through your dev server.** The backend doesn't accept calls from a web page on another address yet (there is
no CORS setup). In development, let Vite pass them on:

```ts
// vite.config.ts
export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/v1': 'http://localhost:8000' } },
})
```

Then call `/v1/...` without a host. Before you deploy, agree with the backend team on one address for both, or on CORS.

**3. Set up Google sign-in.** Ask the backend team for the Google client ID. It must be **the same one** the backend uses, or every
sign-in fails. Your own address, such as `http://localhost:5173`, must be added to it in the Google console as an authorised
JavaScript origin.

**4. Point emails at your app.** To make a Guardian's email link open your own page, add this to `backend/.env` and restart:

```bash
PROVEIT_WEB_APP_URL=http://localhost:5173
```

`backend/.env` only reaches Docker if `infra/.env` contains `PROVEIT_ENV_FILE=.env`.

**5. Optional: generate TypeScript types** from the running backend, so they always match:

```bash
npx openapi-typescript http://localhost:8000/openapi.json -o src/api-types.ts
```

## Rules for every request

**Sign-in.** Send the session token on everything except the catalogue, signing in and opening a Guardian's link:

```
Authorization: Bearer <session_token>
```

**Errors** always look the same:

```json
{ "code": "conflict", "message": "Your date of birth is already set and can't be changed.", "request_id": "9f2c…" }
```

- Decide what to do from the **HTTP status**. `message` is safe to show to the person.
- The exception is a 422 with the code `invalid_request`. Its message lists field names, so show your own wording.
- A 429 with the code `daily_limit_reached` is the tutor's daily limit, not sending too fast. See [the tutor](#the-tutor).
- Show or log `request_id`, so the backend team can find the request. It's also in the `X-Request-ID` header.

| Status | Meaning | What to do |
| --- | --- | --- |
| 401 | Not signed in, or the session has ended | Forget the token and show sign-in |
| 402 | This Concept needs Premium | Show what Premium adds |
| 403 | Signed in, but not allowed | Show the message. For a student, read `next_step` again |
| 404 | Not found, or not theirs | Show "not found" |
| 409 | Can't be done in the current state | Show the message, then reload the data |
| 413 | The upload is too large | Show the message |
| 422 | Something sent is missing or wrong | Point at the field |
| 429 | Too many tries | Show the message. If there is a `Retry-After` header, wait that many seconds |
| 500, 503 | Our problem | Offer to try again |

**204 and 202.** Many actions answer with 204 and no body. Don't try to read JSON from it.

**Lists come in pages.** The answer is `{ "items": [...], "next": ... }`. To get the next page, send `next` back as `after`.
When `next` is `null`, you have everything. `limit` is 50 by default and 100 at most.

**Dates.** A date is `2009-04-23`. A time is ISO 8601 in UTC, so convert it to Indian time before you show it.

**A small client** that follows these rules:

```ts
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly requestId: string,
  ) {
    super(message)
  }
}

let token: string | null = null
export const setToken = (value: string | null) => {
  token = value
}

export async function api<T = void>(method: string, path: string, body?: unknown): Promise<T> {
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

  if (response.status === 401) setToken(null)
  let error = { code: 'unknown', message: 'Something went wrong. Please try again.', request_id: '' }
  try {
    error = JSON.parse(text)
  } catch {
    // Not from our backend, for example a proxy that can't reach it.
  }
  throw new ApiError(response.status, error.code, error.message, error.request_id)
}

type Page<T> = { items: T[]; next: string | number | null }

export async function allPages<T>(path: string): Promise<T[]> {
  const items: T[] = []
  let after = ''
  for (;;) {
    const page = await api<Page<T>>('GET', `${path}?limit=100${after}`)
    items.push(...page.items)
    if (page.next === null) return items
    after = `&after=${encodeURIComponent(page.next)}`
  }
}
```

## Signing in

1. Show [Google's sign-in button](https://developers.google.com/identity/gsi/web/guides/display-button). Students, Guardians
   and staff all use the same one.
2. Google gives your callback a `credential`. Send it to the backend:

```ts
const session = await api<{ session_token: string; expires_at: string }>(
  'POST', '/v1/auth/google', { id_token: google.credential },
)
setToken(session.session_token)
```

3. Read `GET /v1/me` to find out who they are and what to show next.

| Status | Meaning |
| --- | --- |
| 401 | Google's token was wrong or too old. Let them try again |
| 403 | This account is being deleted. Show the message |
| 429 | Too many tries from this address |
| 503 | Google can't be reached right now |

- The first sign-in creates the account. There is no separate sign-up.
- A session lasts 30 days and isn't extended. When it ends you get a 401, and they sign in again.
- `POST /v1/auth/sign-out` ends this session only. Other devices stay signed in.
- Treat the session token like a password. Never put it in an address, a log or an analytics tool.

## Getting a student ready: `next_step`

Most students are under 18, and they can't use personal features until a Guardian approves. You don't need to work out the rules.
`GET /v1/me` tells you which screen to show:

```json
{
  "id": "5b0c…",
  "name": "Asha Verma",
  "email": "asha@example.com",
  "date_of_birth": null,
  "next_step": "give_date_of_birth"
}
```

| `next_step` | Screen to show | Endpoint |
| --- | --- | --- |
| `give_date_of_birth` | Ask for their date of birth | `PUT /v1/me/date-of-birth` |
| `get_guardian_consent` | Under 18: ask for their Guardian's email address | `POST /v1/consent/requests` |
| `give_consent` | 18 or over: show the notice and ask them to agree | `POST /v1/consent` |
| `consent_withdrawn` | Explain that access has ended. This is final | None |
| `null` | Nothing is left to do. Show the app | |

Read `/v1/me` again after each step and whenever you get a 403. Don't work out a student's age in the frontend.

**Guardians and staff get a `next_step` too, but it's only meant for students.** Choose the screen from where the person came in:
someone who opened a Guardian's link needs the Guardian screens, whatever `next_step` says.

### Date of birth
```ts
await api('PUT', '/v1/me/date-of-birth', { date_of_birth: '2009-04-23' })
```
**It can be set only once.** Ask them to confirm it first. A second try gives a 409. The answer is the updated profile.

### Under 18: ask a Guardian
```ts
await api('POST', '/v1/consent/requests', { guardian_email: 'parent@example.com' })
```
- The answer is a 202: the email is on its way. Show "We've emailed your Guardian".
- `GET /v1/consent` now has the status `waiting`. Check it when the student comes back to the page, not every second.
- Sending again replaces the earlier link. The limit is 3 requests a day, and then you get a 429.
- A 409 means the request isn't possible, for example because they entered their own address. Show the message.

### 18 or over: agree for themselves
```ts
const { notice } = await api<{ status: string; notice: { version: string; text: string } }>(
  'GET', '/v1/consent',
)
// Show notice.text. When they agree:
await api('POST', '/v1/consent', { notice_version: notice.version })
```
Always show the text you get from the API, and send back **the version you showed**. If the wording has changed since, you get a
409: load it again and ask again.

`status` is one of `not_given`, `waiting`, `active`, `withdrawn` or `account_deleted`.

## Guardian screens

### Approving
The email links to `<your app>/consent#<token>`, so your app needs a page at `/consent`. The part after `#` is a secret that
works once. Read it with `location.hash.slice(1)`, and never put it in a query string or a log.

1. Show who is asking. This needs no sign-in and doesn't use up the link:

```ts
const request = await api<{ student_name: string; notice: { version: string; text: string } }>(
  'POST', '/v1/consent/requests/open', { token: linkToken },
)
```

2. Ask them to sign in with Google. It can be a different address from the one that got the email, but not the student's account.
3. If `date_of_birth` in `/v1/me` is `null`, ask for it. A Guardian must be 18 or over.
4. When they agree, approve:

```ts
await api('POST', '/v1/consent/requests/approve', {
  token: linkToken,
  notice_version: request.notice.version,
})
```

| Status | Meaning |
| --- | --- |
| 403 | Under 18, no date of birth yet, or the student's own account |
| 404 | The link is used, replaced or older than 7 days. The student must send a new one |
| 409 | The notice has changed. Show it again |

Keep the token in memory while they sign in, because moving to another page loses the part after `#`.

### Their students
`GET /v1/guardian/students` lists the students they approved, each with an `id`, a `name` and a `consent` status. A student who turns 18 leaves
the list.

`DELETE /v1/guardian/students/{id}/consent` withdraws consent. **Ask them to confirm first, because it can't be undone.** The student
loses access at once, and their data is deleted within 7 days.

## The catalogue

Public, so it needs no sign-in. It shows only approved content.

| Endpoint | Each item has |
| --- | --- |
| `GET /v1/catalogue/chapters` | `code`, `name`, `unit`, `subject`, and `concepts` (how many) |
| `GET /v1/catalogue/chapters/{code}/concepts` | `code`, `name`, `problems` (how many), and `free` |
| `GET /v1/catalogue/concepts/{code}/problems` | `code`, `type`, `difficulty` from 1 to 5, and `estimated_minutes` |

```ts
type Chapter = { code: string; name: string; unit: string; subject: string; concepts: number }
const chapters = await allPages<Chapter>('/v1/catalogue/chapters')
```

- To build a menu, group the Chapters by `subject` and then `unit`.
- Codes such as `PHY.ROT.TORQUE_LEVER` never change, so they are safe in your addresses. Names can change.
- `type` is `numeric`, `mcq_single` (one right option) or `mcq_multi` (one or more).
- Question text isn't here on purpose. Students get it when they open a Problem.

### Free and Premium
Every student starts on Free. `GET /v1/student/plan` gives `{ "plan": "free" | "premium", "premium_until": time or null }`.

- Show a Concept as locked when its `free` is `false` and the student's plan is `free`.
- Using a locked Concept gives a 402. This can also happen halfway through, because Premium ends at midnight in India on its last
  day. Read the plan again when you get one.

## Solving Problems

A student's work on one Problem is an Attempt.

| Endpoint | What it does |
| --- | --- |
| `POST /v1/student/attempts` with `{ problem }` | Open a Problem by its code. Carries on with their open Attempt if there is one |
| `GET /v1/student/attempts` | Their Attempts, newest first. Add `status=open` for the ones to carry on with |
| `GET /v1/student/attempts/{id}` | The question, their working, their answers and the unlocked Hints |
| `PUT /v1/student/attempts/{id}/working` with `{ text }` | Save **all** of their typed working, up to 20,000 characters |
| `POST /v1/student/attempts/{id}/answers` | Mark an answer. Send `request_id`, and either `number` or `options` such as `["B", "D"]` |
| `PUT /v1/student/attempts/{id}/hints/{number}` | Unlock Hint 1, 2, 3 or 4, in order. Asking for the same one again shows it again |
| `POST /v1/student/attempts/{id}/solution` | The full solution, as `{ steps: [{ text, latex, image }] }` |
| `GET /v1/student/attempts/{id}/fresh-problem` | A Problem to try alone, as `{ problem }`. It is `null` when none is left |

- **`request_id`:** make one with `crypto.randomUUID()` for each new answer. If the network fails, send the same one again: the answer
  counts once.
- **`result`** is `correct`, `partly_right` or `wrong`. `partly_right` means at least one right option, but not the exact set. Don't
  suggest which.
- **`status`** is `open`, `solved` or `read_only`. An Attempt becomes read-only after 30 days without work. To try again, open the
  Problem again.
- Save the working a second or two after they stop typing, not on every key.
- The question, options and Hints can contain maths between `$` signs. A solution step's `latex` is all maths, without `$`, and can
  be empty.
- **Hints:** ask for the Hint after the last one in `hints`. `hints_left` says how many are still locked. Students can ask before
  answering, but not once the Attempt is solved or read-only.
- **The solution:** show the button when `solution_unlocked` is `true`. That is after every Hint and one more try, or once the
  Problem is solved. Before that, the endpoint gives a 409.
- **`solve`** is `null` until the Problem is solved, then `independent` or `assisted`. Any Hint, tutor reply, or opening the
  solution before solving makes it `assisted`. Tell the student before their first Hint or message to the tutor.
- **`fresh`** is `true` if they had never opened this Problem before.
- **Fresh Problem:** offer one after an `assisted` solve. It is ready once the Problem is solved or its solution was opened, and gives
  a 409 before that. Open it like any other Problem, with its `code`. When `problem` is `null`, say there are no unseen ones left.
- **Images:** `problem.images` go with the question. An option, a Hint and a solution step can each have an `image`, or `null`. Each
  image has a `link` and an `alt` text. Show it with `<img src={image.link} alt={image.alt}>`. A link works for 10 minutes, so if an
  image fails to load, read the Attempt or open the solution again.

## The tutor

A student can talk to the tutor about an Attempt.

| Endpoint | What it does |
| --- | --- |
| `GET /v1/student/attempts/{id}/tutor/messages` | `opening`, a line to show first, `replies`, today's limit, and past turns, newest first |
| `POST /v1/student/attempts/{id}/tutor/messages` with `{ request_id, text }` | Send a message, up to 2,000 characters, and receive the reply |

The reply arrives as it is written, as server-sent events:

| Event | Data |
| --- | --- |
| `hint` | The Hint the tutor just unlocked, in the same shape as in the Attempt's `hints`. Comes before any text |
| `fresh_problem` | `{ code, concept, type, difficulty, estimated_minutes }`: a Problem the tutor offers. Comes before any text |
| `text` | `{ text }`: the next sentence. Add it to the end of the reply |
| `done` | `{ id, assisted, replies }`: the reply is finished. `assisted` says whether the Attempt has had help |
| `error` | `{ message }`: show the message. Keep any text that already arrived |

`EventSource` can't send a `POST`, so read the stream with `fetch`:

```js
const response = await fetch(`${API}/v1/student/attempts/${id}/tutor/messages`, {
  method: "POST",
  headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
  body: JSON.stringify({ request_id: requestId, text }),
});
if (!response.ok) throw await response.json(); // the usual error, before any reply

const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
let waiting = "";
for (;;) {
  const { done, value } = await reader.read();
  if (done) break;
  waiting += value;
  const events = waiting.split("\n\n");
  waiting = events.pop(); // not complete yet
  for (const event of events) {
    const [, name, data] = event.match(/^event: (.*)\ndata: (.*)$/);
    handle(name, JSON.parse(data));
  }
}
```

- **`request_id`:** works as it does for answers. If the connection drops, send the same one again to get the saved reply. A 409 means
  the reply is still being written, so wait a second or two. If nothing arrived before an `error`, the same one tries again.
- **`hint`:** the tutor can unlock the next Hint itself. Show it in the conversation and in the list of Hints, and lower `hints_left`
  by one. It counts as help, like a Hint the student opens.
- **`fresh_problem`:** show a button that opens the Problem with its `code`, as for any other. Its `concept` can be one that comes before
  this one. Past turns have `hint` and `fresh_problem` too, or `null`. A turn has at most one of them.
- The first words can take a few seconds, because the tutor decides what to do before it writes. Show that it is thinking.
- **A turn's `status`** is `writing`, `done` or `failed`. A `failed` turn can have part of a reply, or none.
- **`replies`** is `{ limit, left, resets_at, notice }`, over all of the student's Attempts. Show `notice` when it isn't `null`. Read
  the numbers from here, because they are settings and can change.
- **At the limit,** a new message gives a 429 with the code `daily_limit_reached`. Turn off the message box until `resets_at`, and keep
  Hints and the answer box working. Getting a saved reply again still works. A reply that fails doesn't use one up.
- One message at a time: a second gives a 409 until the first reply ends. More than 10 a minute gives a 429 with `Retry-After`.
- Students can keep talking after solving, but not once the Attempt is read-only. That gives a 409, and the `GET` still works.
- The tutor never says whether an answer is right. Keep the answer box in view, so that they can submit it.
- Text can contain maths between `$` signs.

## Account settings

`DELETE /v1/me` deletes the account. Ask them to confirm first. It signs them out everywhere, can't be undone, and deletes their
data within 7 days. Until that's done, signing in again gives a 403.

A 409 means something must happen first, and the message says what. For example, a Guardian must withdraw consent for their
students.

## Staff screens

`GET /v1/staff/me` gives the person's roles, or a 403 if they aren't staff. Use it to choose what to show. The backend checks the
role on every request as well.

| Role | Can do |
| --- | --- |
| `author` | Upload content, read it and edit it |
| `approver` | Read and edit content, approve or reject it, choose the live Content Set and the free Concepts |
| `admin` | Give and remove roles, grant and end Premium |

A person can have several roles. An admin doesn't get the other two automatically.

### People and roles (admin)
| Endpoint | What it does |
| --- | --- |
| `POST /v1/staff/find` with `{ email }` | Find an account. They must have signed in once |
| `GET /v1/staff` | Everyone with a role |
| `PUT` or `DELETE /v1/staff/{account_id}/roles/{role}` | Give or remove a role |
| `GET /v1/staff/changes` | The record of every change |

### Premium (admin)
| Endpoint | What it does |
| --- | --- |
| `GET /v1/staff/students/{account_id}/premium` | The student's plan, and its last 50 changes |
| `PUT /v1/staff/students/{account_id}/premium` with `{ ends_on }` | Give Premium until the end of that day in India. Replaces any earlier end |
| `DELETE /v1/staff/students/{account_id}/premium` | End it now |

Find the student's `account_id` with `POST /v1/staff/find`.

### Free Concepts (approver)
`GET /v1/staff/concepts/{code}/free` gives the setting and its last 50 changes. `PUT` with `{ "free": true }` or `false` changes it.

### Uploading content (author)
Send the zip file itself as the body, not a form:

```ts
const response = await fetch('/v1/staff/content-imports?content_set=starter', {
  method: 'POST',
  headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/zip' },
  body: file, // from <input type="file">
})
```

You get a 202 with an `id`. Then read `GET /v1/staff/content-imports/{id}` every second or two while its `status` is `waiting`.

| `status` | What to show |
| --- | --- |
| `imported` | Saved as drafts. Show the warnings in `issues` |
| `refused` | The files have errors and nothing was saved. Show `issues` |
| `failed` | Our problem. It's tried again by itself, so check for another minute before giving up |

Each entry in `issues` has a `level`, `message`, `file`, `field` and `line`. The last three can be `null`.

### Reviewing content (author and approver)
`{kind}` is `concepts` or `problems`.

| Endpoint | What it does |
| --- | --- |
| `GET /v1/staff/content/{kind}` | The drafts. Filter with `status`, `content_set` and `concept` |
| `GET /v1/staff/content/{kind}/{id}` | One in full, with its answer, Hints and past decision |
| `PUT /v1/staff/content/{kind}/{id}` | Edit. Send `updated_at` and **all** of `content`, not only what changed |
| `POST /v1/staff/content/{kind}/{id}/approve` | Approver only. Send `updated_at` |
| `POST /v1/staff/content/{kind}/{id}/reject` | Approver only. Send `updated_at` and a `note` |

- **Send back the exact `updated_at` text you received.** Don't turn it into a JavaScript `Date` first, because that drops digits and the
  request is refused. It makes sure nobody approves a draft that changed while they were reading.
- After an edit, use the answer's `id`. Editing something already approved or rejected creates a new draft with a new `id`.
- People listed in `contributors` can't approve that draft, so hide the button for them.
- Approve a Concept before its Problems.
- Text has maths between `$` signs, written in LaTeX. A solution step's `latex` field is all maths, without `$`. Show both with KaTeX.
- **Images:** `content` names each image and its alt text. `image_links` in the same answer says where to load it, by file name:
  `<img src={draft.image_links[image.file]} alt={image.alt}>`. Always use `<img>`, and never put an SVG's code in your page.
  - A link needs no session and stops working after 10 minutes. If an image fails to load, get the draft again.
  - A link that starts with `/` is on the API's own address. Others are complete addresses.
  - An image missing from `image_links` was never uploaded.
- A Hint is plain text, or `{ text, image }` if it has an image.
- The fields inside `content` are explained in the
  [content format guide](content/physics/rotational-motion-content/content-format-guide.md).

### The live Content Set (approver)
`GET /v1/staff/concepts/{code}/live-set` shows which set students see, the sets it can switch to, and past switches. `PUT` the same address with
`{ "content_set": "regenerated-v1" }` to switch. Students see the new set at once, and you can switch back.
