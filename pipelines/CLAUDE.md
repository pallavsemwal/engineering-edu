# pipelines/ — local conventions

Offline jobs that run outside the request path: nightly IRT calibration, content import,
retention clean-ups. Nothing here is built yet; the first pipeline sets up its own uv project.

- Jobs must be idempotent and safe to re-run.
- Read and write Postgres in batches; never load a whole high-volume table into memory.
- Work on opaque IDs. Pipelines never need names, emails or phone numbers.
- Each pipeline gets a spec in docs/specs/ and, for modelling choices, an ADR.
