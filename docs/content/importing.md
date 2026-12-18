# Importing content

How an author gets Concept and Problem files into ProveIt. The files follow the
[format guide](physics/rotational-motion-content/content-format-guide.md).

## Steps
1. Zip the folder that holds your files. If it has a `content` folder inside, only that is read.
2. Send it to `POST /v1/staff/content-imports`, with:
   - `content_set`: the name of the set, such as `starter`. A new name creates a new set.
   - `unit`: the Unit of these Chapters, such as `Rotational motion`. The format has no Unit field, so give it here. You can
     also add an optional `unit:` line to a `_concept.yaml`.
3. Read the report at `GET /v1/staff/content-imports/{id}`.

| Status | Meaning |
| --- | --- |
| `waiting` | Not checked yet |
| `imported` | Saved as drafts. Read the warnings |
| `refused` | At least one file has an error, so **nothing was saved**. Fix them and upload again |
| `failed` | Something went wrong on our side. It is tried again by itself |

## Good to know
- **Uploading the same files again is safe.** Nothing new is created.
- **A changed file updates its draft.** Once a Problem is approved or rejected, add 1 to its `version` first.
- **Everything starts as a draft,** whatever `review.status` says. Names under `review` are not saved.
- **A Chapter keeps its first name and Unit.** A different one gives a warning.
- **Underscores in codes are fine.** A prerequisite with no file yet gives a warning.
- **Pictures are not imported yet** (#18). You get a warning, and only the name and alt text are saved.
- **Limits:** 20 MB for a zip, 1,000 content files, 256 KB for each file.

## Adding another source
Each source has one converter in `backend/app/services/content/sources.py` that turns its files into our format. Add a function
to `SOURCES`, and checks, errors and saving work without other changes.
