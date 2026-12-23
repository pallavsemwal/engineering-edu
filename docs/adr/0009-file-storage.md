# ADR-0009: Keep files in S3-format storage, behind a setting

- Status: Accepted
- Date: 2026-12-23
- Deciders: Pallav Semwal (approved `boto3`), Tech team

## Context
Problems have images (#18), and Notebook Photos come later (#36). Files must be private, stay in India and survive a server
being replaced. Hosting isn't chosen yet.

## Decision
Use one small interface, `app/core/storage.py`, with two choices set by `PROVEIT_STORAGE`:
- `folder`, for development only. The app serves the files itself.
- `s3`, for any service that speaks Amazon S3's format, through Amazon's `boto3` library. The app refuses to start outside
  local development without it.

Files are never public. The API gives out a signed link for each file, which works for 10 minutes by default.

## Alternatives considered
- Keep files in Postgres: nothing new to run, but backups grow quickly, and every image takes the API's time.
- Sign the requests ourselves: no new package, but a mistake in security code is easy to make and hard to notice.
- Wait until hosting is chosen: the ticket needs storage now, and the hosts we are considering all offer this format.

## Consequences
- The bucket must be private and in an India region. That is a setup step: the code can't check it.
- Anyone who has a link can open that one file until it expires.
- Images are never deleted, because an old approved version may still use them. Notebook Photos will need their own deletion rules.
