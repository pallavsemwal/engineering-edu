# Spec: Guardian consent

- Ticket: #13
- Status: in review
- Owner: Tech team
- Last updated: 2026-12-17

## Why
Most students are under 18. We can't handle their learning data until a Guardian agrees, and we must be able to prove what
was agreed and when.

## What (intuition first)
Consent works like a logbook. We only ever add lines: "approved" or "withdrawn". The latest line decides whether a student
can use the app, and the server looks at it on every personal request.

**Under 18**
1. The student signs in, gives their date of birth and enters their Guardian's email address.
2. The Guardian gets an email with a link. Opening it shows who is asking and what they would be agreeing to.
3. The Guardian signs in with Google, gives their own date of birth and approves.
4. The two accounts are linked, and the student can start. The Guardian can withdraw at any time.

**18 and over:** the student agrees for themselves, in the same logbook.

## Out of scope
- Stronger ID checks. The Guardian check is one replaceable function, so they can be added later.
- Deleting the data after consent is withdrawn (#14), and refunds (#23). This ticket stops access.
- The screens, and the final wording of the email and the consent notice

## API
| Endpoint | Who | What it does |
| --- | --- | --- |
| `POST /v1/consent/requests` | Student under 18 | Email a Guardian. Replaces any earlier request |
| `GET /v1/consent` | Student | Waiting, active or withdrawn |
| `POST /v1/consent` | Adult student | Agree for themselves |
| `POST /v1/consent/requests/open` | Anyone with the link | The student's name and the notice. Doesn't use up the link |
| `POST /v1/consent/requests/approve` | Guardian | Approve. Uses up the link |
| `GET /v1/guardian/students` | Guardian | The students linked to them, in pages |
| `DELETE /v1/guardian/students/{id}/consent` | Guardian | Withdraw |

- `GET /v1/me` keeps telling the app what to do next. Adults now get a new step, `give_consent`, before they can start.
- Links are sent in a request body, never in an address, so they don't end up in logs.

## Data
- `consent_requests`: student, Guardian's email address, hash of the link, when it expires, when it was used. The address is
  cleared when the request is used, replaced or expired.
- `consent_events`: the logbook. Student, who acted, approved or withdrawn, version of the notice, and time. The database
  itself refuses edits and deletes.
- `guardian_links`: student and Guardian. One Guardian for each student.

A request with an unknown, used or expired link always gets the same answer.

## Compliance
- Every personal student endpoint uses one shared check. A test finds all of them and confirms that an under-18 without
  consent is refused, as it does for staff endpoints.
- Before consent we hold only the name, email address and date of birth, which are needed to ask for it.
- The Guardian's address and the student's name never reach logs or AI prompts. The background job gets only the request ID.
- **The email provider must handle the messages in India,** because they hold a child's name and a Guardian's address.
- The Guardian sees names and consent status here. The Overview is #28.

**A limit to know about:** an email link can't prove who is holding it. A student could use an adult friend's account. The
Guardian must be 18 or over and use a different account from the student, but only a stronger ID check would close this gap.

## Scale
Emails go through a background job. The consent check adds one indexed query to each personal request.

## Edge cases
- Email scanners open links automatically. Opening doesn't approve anything.
- Two people approving the same link at once: only one succeeds.
- Limits: 3 requests a day for each student, and 5 emails a day to each address, so that nobody can use us to send spam.

## Tests
Through the API, with real Postgres and Redis and a local inbox in place of the email provider. One test for each rule above,
plus a student reaching the app from sign-in to approval.

## Acceptance criteria
As in #13.

## Open questions
Each has a suggested answer, and "yes" accepts it.
1. Does the link work for 7 days? *Suggested: yes, as a setting.*
2. Can the Guardian approve with a Google account that differs from the emailed address? *Suggested: yes. Many people's
   usual address isn't a Google one.*
3. When a student turns 18, does the Guardian's access end, and must the student agree for themselves? *Suggested: yes.*
4. Is withdrawing final, so that data is deleted within 7 days and the student would start again? *Suggested: yes.*
5. May we add Mailpit, a free test inbox in Docker, for development? *Suggested: yes. It never runs in production.*
6. Do we send through ordinary SMTP, so that any provider works by changing settings? *Suggested: yes. It needs no new
   package. Amazon SES in Mumbai is a good first choice for real emails.*
