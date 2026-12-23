# Importing content

How an author gets Concept and Problem files into ProveIt. The files follow the
[format guide](physics/rotational-motion-content/content-format-guide.md).

## Steps
1. Zip the folder that holds your files. If it has a `content` folder inside, only that is read.
2. Send it to `POST /v1/staff/content-imports`, with:
   - `content_set`: the name of the set, such as `starter`. A new name creates a new set.
   - `unit`: only if your `_concept.yaml` files have no `unit:` line. For example, `Mechanics`.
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
- **Put images in the zip,** in the same folder as the Problem that uses them. A missing, unsafe or oversized image, or one without alt
  text, is an error. The [format guide](physics/rotational-motion-content/content-format-guide.md#images-and-diagrams) has the rules.
- **A new image under the same name counts as a change,** so an approved Problem needs a higher `version` for it.
- **Limits:** 20 MB for a zip, 1,000 content files, 256 KB for each content file, 500 KB for each image.

## Approving
The easiest way is the approver screen: see `frontend/README.md`. It uses the endpoints below.

An Approver decides what students see, and nobody can approve something they wrote or changed.

1. **See what is waiting:** `GET /v1/staff/content/concepts` and `GET /v1/staff/content/problems` list the drafts.
2. **Read one in full:** `GET /v1/staff/content/problems/{id}`.
3. **Decide:** `POST .../approve`, or `POST .../reject` with a note. Send back the `updated_at` you saw. If the draft has changed
   since, you are asked to look again.

- Approve a Concept before its Problems.
- A Problem imported before images worked can't be approved until it is uploaded again with its images.
- Editing can change alt text. To change the image itself, upload it.
- To change something approved, upload it with a higher `version`, or edit it with `PUT`. The approved one stays live until the
  new one is approved.

## Which Content Set students see
Each Concept has one live set. The first set it is approved in goes live by itself. After that, an Approver switches with
`PUT /v1/staff/concepts/{code}/live-set`, and can switch back in the same way. Nothing is deleted.

A Concept needs Premium until an Approver makes it free with `PUT /v1/staff/concepts/{code}/free`. That choice stays when its
content is replaced.

Anyone can browse what is live at `GET /v1/catalogue/chapters`.

## Adding another source
Each source has one converter in `backend/app/services/content/sources.py` that turns its files into our format. Add a function
to `SOURCES`, and checks, errors and saving work without other changes.
