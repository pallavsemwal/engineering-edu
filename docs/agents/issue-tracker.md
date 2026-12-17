# Issue tracker: GitHub

Issues live in GitHub Issues. Use the `gh` CLI from inside this repo.

- Create: `gh issue create --title "..." --body-file <file>`
- Read: `gh issue view <number> --comments`
- List: `gh issue list --state open --json number,title,labels`
- Comment: `gh issue comment <number> --body-file <file>`
- Label: `gh issue edit <number> --add-label "..."` / `--remove-label "..."`
- Close: `gh issue close <number> --comment "..."`

"Publish to the issue tracker" means create a GitHub issue.
Issues and PRs share numbers: for a bare `#42`, try `gh pr view 42`, then `gh issue view 42`.

## Specs

The full spec lives in `docs/specs/`. Its issue holds a short summary and a link to it.

## Privacy

Never put student or guardian personal data in issues or comments.

## PRs as a request surface

**Off.** Set to **on** to have `triage` include external PRs.
External means the author is not an owner, member or collaborator.
