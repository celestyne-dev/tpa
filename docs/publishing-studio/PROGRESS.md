# TPA Publishing Studio — progress and continuation notes

Single source of truth for the 2027 publishing modernisation. Update after each milestone.

## Branches and PRs

| Branch | Base | PR | State |
| --- | --- | --- | --- |
| `claude/tpa-phase0-baseline` | `main` | #23 | Consolidated baseline + Phase 0.1 security. Head `115fdcaab189`. **Approved, merge blocked by an automated safety check in the assistant session — merge it yourself with "Create a merge commit".** |
| `claude/tpa-publishing-studio` | `claude/tpa-phase0-baseline` | see PR list | This work. Retarget to `main` after #23 is merged. |

Production: `c4a4387` (ancestor of everything here). Database revision on staging and
production: `c3e9a5f17b42`.

## Completed milestones

| # | Commit | What |
| --- | --- | --- |
| 1 | `0d85f34` | Shared import engine (`backend/app/services/imports/`): package reading and limits, ZIP safety, safe YAML, preview → commit/cancel/undo, staging, duplicate detection, transactions, audit. Article Markdown/JSON/ZIP import, Markdown↔blocks converter, Markdown/JSON export, duplication. Table `content_imports`. |
| 2 | `ce943ed` | Learning programme imports (`tpa.programme/1`): course/masterclass/workshop/series/challenge/guided programme, modules, lessons (lesson blocks, video, audio link, reflection questions), quizzes/reflections/self-assessments, images. `courses.format`. Lessons accept YouTube/Vimeo videos. |
| 3 | `14e4912` | Digital product imports (`tpa.product/1`): ebooks, workbooks, journals, planners, etc.; cover, 3D mockup and preview images; protected files validated and stored privately; draft prices only when stated and permitted. |
| 4 | `0fabde1` | CMS: **Content › Publishing Studio** (`/admin/studio`), import flow (`/admin/studio/import`), import history (`/admin/studio/imports`), programme format in "New course", article Export/Duplicate. |
| — | (this commit) | This document and `DEPLOYMENT.md`. |

## How it behaves (guarantees)

- Every import is **preview first**; the raw package is staged privately and re-read at
  commit, so what is saved is exactly what was validated.
- Imports create **drafts only**. They never publish, schedule, request a site build, put a
  product on sale, enrol learners, grant access, issue certificates or send email.
- One transaction per commit; a failure rolls back every record and removes files written
  (public images and private product files). Tested.
- Undo removes only records unchanged since the import and never published (articles: lock
  version; programmes: fingerprint of course/modules/lessons/assessments; products: lock
  version, no orders or entitlements). Imported images are removed only if unused.
- Permissions reuse the existing ones: articles need `articles.create`; programmes need
  `courses.create` + `courses.manage_curriculum` + `courses.manage_assessments`; products
  need `products.create` + `products.manage_files` (prices also `products.manage_prices`).
  Only the uploader can confirm a preview; undoing someone else's import needs the delete
  /archive permission of that content type.
- Limits: 25 MB package, 500 entries, 250 MB expanded, per-entry compression ratio, 1 MB per
  text document, 10 MB per image, product file limit from `PRODUCT_FILE_MAX_MB`, 50
  articles per bundle, 60 modules / 400 lessons / 60 assessments per programme.
- Refused: absolute/`..`/backslash paths, symlinks, duplicate names, encrypted ZIPs, YAML
  anchors/aliases and tags, raw HTML, code blocks, `javascript:`/`data:` links, web image
  URLs (images must be in the package or `media:ID`).

## Formats and templates

Templates are served from `backend/app/data/import_templates/` (download links in the
import screen): `article-example.md`, `article-example.json`, `articles-bundle.zip`,
`programme-example.yaml`, `programme-package.zip`, `product-package.zip`. Every template
imports cleanly (tested).

## Tests

- Backend: `tests/test_imports_articles.py` (37), `tests/test_imports_programmes.py` (20),
  `tests/test_imports_products.py` (19), migration upgrade/downgrade test for
  `a4d7e2c9b630`, updated lesson-video test. Full local SQLite run: see the PR.
- Frontend: `src/admin/PublishingStudio.test.jsx` (9); full suite 758 passing; lint 0 errors
  (10 pre-existing warnings), Prettier clean.

## Database migrations

| Revision | Change | Reversible |
| --- | --- | --- |
| `a4d7e2c9b630` | + `content_imports`; + `courses.format` (default `course`) | Yes. Downgrade drops both: import history and non-"course" formats are lost; imported drafts remain. |

Single head `a4d7e2c9b630`. Not run on staging or production.

## Known issues / decisions

- **Pillow GHSA-rr9w-vmjp-9cg9** (no fixed release): unreachable here (no ImageMath, TIFF
  refused before decoding), pinned by tests; the dependency check stays red until Pillow
  ships a fix. Not suppressed.
- Imports are synchronous and bounded by the limits above (largest realistic package
  finishes in seconds). A background job is not needed yet.
- `mode: update` (changing existing records by import) is refused on purpose; existing
  content is edited in the CMS, so learner progress and live pages are never overwritten.
- Programme `resources` and product `sample_file` are reported and skipped: worksheets
  belong to the course's product (`::: download` with its `file_id`), public sample files
  have no storage type yet.
- Audio uploads in lessons are not available; `audio_url` becomes a "Listen" link.
- Learning paths (sequences of courses) are refused with a clear message.
- Public course pages receive `format` in the API; showing a "Masterclass"/"Challenge"
  label on the public site is not designed yet (no visual change was made).

## Outstanding (priority order)

1. Quotes and affirmations bulk import (CSV/JSON/Markdown) with attribution review —
   audit `docs/quotes.md` and the quote collection model first.
2. Page builder Markdown/JSON import (no overwrite of live legal pages; explicit preview
   for updates) and page duplication.
3. Newsletter edition import (draft only; never sends).
4. Media library: bulk metadata editing, duplicate report (upload already de-duplicates
   by checksum), usage-safe replacement (exists) — review gaps.
5. Programme/product exports as packages; quote exports.
6. Learning paths; public format labels; audio uploads.

## Continue from here

```bash
git fetch origin && git switch claude/tpa-publishing-studio
cd backend && python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest tests/test_imports_articles.py tests/test_imports_programmes.py tests/test_imports_products.py
cd ../frontend && npm ci && npx vitest run src/admin/PublishingStudio.test.jsx
```

New importers plug into `backend/app/services/imports/engine.py` (`register()`; implement
`parse`, `check_slug`, `commit`, `undo_problem`, `undo`) and appear automatically in the
Studio import screen through `/admin/imports/kinds`. Add the kind to
`models/imports.py:IMPORT_KINDS` (check constraint; needs a migration if new).
