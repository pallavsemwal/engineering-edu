# Domain docs

Layout: single-context.

- `GLOSSARY.md` (repo root): domain terms
- `docs/adr/`: numbered decision records

Before exploring or changing code, read `GLOSSARY.md` and the ADRs for that area.
If they don't exist yet, carry on; `domain-modeling` creates them when needed.

- Use glossary terms in issues, tests and code. Avoid synonyms.
- If a term is missing, flag it for `domain-modeling`.
- If your work contradicts an ADR, say so. Reversing a decision needs a new ADR.
