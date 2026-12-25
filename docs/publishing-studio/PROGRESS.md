# TPA Publishing Studio — progress and continuation notes

Single source of truth for the 2027 publishing modernisation. Update after each milestone.

## Branches, PRs and what is live

| Branch | Base | PR | State |
| --- | --- | --- | --- |
| `claude/tpa-phase0-baseline` | `main` | #23 | Merged (merge commit `d78fe78`). |
| `claude/tpa-publishing-studio` | `main` | #24 | Merged (merge commit `dfd52b8`) and **deployed to production** on 2026-12-25. |
| `claude/tpa-learning-paths-templates` | `main` | phase 2 | Learning paths + saved content templates. Not merged or deployed until the owner approves. |

**Live production (baseline for phase 2):** commit `dfd52b8710e70794a6328067236cbe1dbcbcfba3`,
checkout `/var/www/tpa-production-studio-dfd52b8`, systemd drop-in
override `"z" × 64 + "-publishing-studio.conf"` (recorded in `/etc/tpa-studio/production.state`) on `tpa-production-api` and `tpa-publish-worker`, database
`a4d7e2c9b630`, release `/var/www/tpa-production-site/releases/20261225-123251-job218`.
The previous checkout `/var/www/tpa-production-seo-c4a4387` is kept. Staging is left as it
is (database `a4d7e2c9b630`, behind HTTP Basic authentication). Claude deploys nothing.

## Completed milestones

| # | Commit | What |
| --- | --- | --- |
| 1 | `0d85f34` | Shared import engine (`backend/app/services/imports/`): package reading and limits, ZIP safety, safe YAML, preview → commit/cancel/undo, staging, duplicate detection, transactions, audit. Article Markdown/JSON/ZIP import, Markdown↔blocks converter, Markdown/JSON export, duplication. Table `content_imports`. |
| 2 | `ce943ed` | Learning programme imports (`tpa.programme/1`): course/masterclass/workshop/series/challenge/guided programme, modules, lessons (lesson blocks, video, audio link, reflection questions), quizzes/reflections/self-assessments, images. `courses.format`. Lessons accept YouTube/Vimeo videos. |
| 3 | `14e4912` | Digital product imports (`tpa.product/1`): ebooks, workbooks, journals, planners, etc.; cover, 3D mockup and preview images; protected files validated and stored privately; draft prices only when stated and permitted. |
| 4 | `0fabde1` | CMS: **Content › Publishing Studio** (`/admin/studio`), import flow (`/admin/studio/import`), import history (`/admin/studio/imports`), programme format in "New course", article Export/Duplicate. |
| — | `de0de36` | This document and `DEPLOYMENT.md`. |
| 5 | `26c473b`, `2194095` | Quotes and affirmations (`tpa.quotes/1`): CSV/JSON/Markdown → draft quote collections (existing format, indexing off); attributions never invented, unverified ones flagged; duplicates within the import and across collections flagged; images between quotes; reflections and practices for affirmations. |
| 6 | `c38e66b` | Newsletter editions (`tpa.newsletter/1`) → draft campaigns through the newsletter service; email-safe blocks; featured articles, products, courses, quotes, resources, buttons; never approved, scheduled or sent. |
| 7 | `1f47a74` | Pages (`tpa.page/1`) → new draft pages (rich text + FAQ + explicit sections) through the page builder; built-in, legal, system and existing addresses refused. |
| 8 | `7014833` | **Bulk publishing** (`/admin/studio/bulk-publish`): choose drafts (articles, quote collections, courses), check them, confirm with the exact count, publish now or schedule (`publish_at`); each item in its own savepoint through the normal publish services; per-item results; `articles.publish`/`courses.publish`; audit `content.bulk_published`; max 50. Products excluded on purpose (prices/payments). |
| 9 | `b495513` | **Exports**: course → programme package ZIP (programme.yaml, modules, lessons as Markdown with lesson blocks, assessments, media); product → product package (no prices, orders or customers; files only with `products.manage_files`; samples included); quote collection → CSV. Round-trip tests re-import each export. |
| 10 | `79cfdb3` | Public format labels: Masterclass, Workshop, Learning series, Challenge, Guided programme on course cards and pages. |
| 11 | `7902376`, `88cda4c` | **Media tools** (`/admin/studio/media-tools`): bulk alt text/caption/credit/category through the normal metadata service (per-item savepoints, audit `media.bulk_updated`); duplicate report (checksum, or name + size) and unused count — nothing deleted or merged. **Publishing calendar** (`/admin/studio/calendar`): scheduled and recent articles, quotes, courses, pages, newsletters, filtered by permission, read-only. |
| 12 | `35ffa7d` | **Audio lessons**: MP3/M4A course-product files (content-sniffed, framing checked); lesson block `audio` {file, title, transcript} that must point at an audio file; played only for entitled learners through the existing short-lived, session-bound download grants; stripped from public previews and course duplicates; `::: audio` in Markdown. Lessons already mix text, images, video, downloads and audio. |
| 13 | `6c5b681` | Newsletter editor: unsaved-change warning and draft recovery in the browser (`useLocalDraft`). Articles, pages, products, courses, assignments, roles and settings already had unsaved-change protection; articles and lessons already autosave and keep revisions. |
| 14 | `df1c4ee` | **Product samples** (`product_samples`, separate from paid files and entitlements): up to 3 free PDF/EPUB/MP3/M4A samples, validated and scanned like paid files, served at `/shop/products/<slug>/samples/<id>` only while published; "Try a free sample" on the product page. File uploads: drag-and-drop, chosen-file and progress feedback. |
| 15 | `bd8ff8c` | Samples in product packages (`samples:`), export and undo; deployment and rollback scripts. |
| P2.1 | `08b94e8` | Migration `c5e1f7a2b948`: `learning_paths`, `learning_path_topics`, `learning_path_items`, `learning_path_enrollments`, `content_templates`; `content_imports.kind` accepts `learning_path`. |
| P2.2 | `9a909a6` | **Learning paths** service and API: admin CRUD, curriculum (ordered, stages, required/optional, notes, duplicates refused), readiness, publish/schedule (scheduler), unpublish, archive/restore, duplicate, usage by course; public directory/detail, related paths, sitemap; learner start, derived progress, "my paths"; `tpa.learning-path/1` import (Markdown/JSON/ZIP), export, guarded undo. |
| P2.3 | `7fe556c` | **Content templates**: library (system starters, private, shared), restricted placeholders, use through the importer (new drafts only), save-as-template with sensitive data stripped, export/import (`tpa.template/1`); unfilled placeholders block publishing of articles, courses, products, pages, learning paths and newsletter approval. |
| P2.4 | `761bf12` | CMS screens (learning paths list/editor, templates library, Save as template buttons, Studio shortcuts), public `/learning-paths` pages, learner dashboard section. |
| P2.5 | `b8dc766` | Production deployment and rollback scripts on the live PR #24 baseline. |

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
- Permissions reuse the existing ones: articles and quotes need `articles.create`;
  programmes need `courses.create` + `courses.manage_curriculum` +
  `courses.manage_assessments`; products need `products.create` + `products.manage_files`
  (prices also `products.manage_prices`); newsletters need `newsletters.create`; pages need
  `pages.create` + `pages.edit`.
  Bulk publishing needs `articles.publish` / `courses.publish`; exports need edit rights
  (`courses.edit`, `products.edit`; paid files also `products.manage_files`); media tools
  need `media.edit`. Only the uploader can confirm a preview; undoing someone else's import needs the delete
  /archive permission of that content type.
- Limits: 25 MB package, 500 entries, 250 MB expanded, per-entry compression ratio, 1 MB per
  text document, 10 MB per image, product file limit from `PRODUCT_FILE_MAX_MB`, 50
  articles per bundle, 60 modules / 400 lessons / 60 assessments per programme.
- Refused: absolute/`..`/backslash paths, symlinks, duplicate names, encrypted ZIPs, YAML
  anchors/aliases and tags, raw HTML, code blocks, `javascript:`/`data:` links, web image
  URLs (images must be in the package or `media:ID`).

## Learning paths (phase 2)

- A path references existing programmes (any course format); it never copies lessons, never
  enrols anyone and never grants access. Free, premium, membership, preview, download and
  certificate rules stay with each course. No path bundle pricing and no path certificate
  in this release (selling whole paths would need commerce changes: a product type linking
  several course entitlements; documented for later).
- Progress = the learner's own course enrolments (`completed_at`). Complete when every
  counted required programme is complete; optional programmes never block. A required
  programme that is no longer public and not completed by the learner stops counting;
  completed ones always count. The first completion time is stored on
  `learning_path_enrollments.completed_at` and kept if the curriculum changes.
- Removing a programme in which learners of the path have progress needs an explicit
  confirmation; their course records are never touched. A published path can only
  require published programmes. Sequential order shows later programmes as locked (guidance
  only; course access is unchanged).
- Permissions reuse the course permissions (`courses.view/create/edit/publish/archive`),
  enforced in the service; audit actions `learning_path.*`.

## Content templates (phase 2)

- Library at `/admin/studio/templates`: 15 read-only starter templates (personal growth
  article, listicle, step-by-step guide, six-module course, masterclass, 7- and 21-day
  challenges, learning path, ebook, workbook, journal, weekly newsletter, quote collection,
  affirmation collection, landing page), plus private and team-shared templates.
- A template is a Publishing Studio package (text files only, ≤ 512 KB) validated by a dry
  run of the matching importer. Using it renders placeholders and runs the importer preview
  + commit: a new draft through the normal services, listed in Import history and undoable
  there. Templates never change content made from them.
- Placeholders: `{{ title }}`, `author`, `topic`, `audience`, `publication_date`,
  `introduction`, `learning_objectives`, `call_to_action`, `edition`, `quote`, `source`.
  Values are one line of plain text (no braces or backslashes; `"` becomes `”`); nothing is
  evaluated. Unfilled placeholders are listed after use and block publication.
- Visibility follows create permissions per content type; only the owner edits a template
  (`users.manage` may edit shared ones); versions increase on every change; audit actions
  `content_template.*`. Save as template strips prices, paid files, samples, images,
  paid-file lesson blocks, product links, learners and sending settings.

## Formats and templates

Templates are served from `backend/app/data/import_templates/` (download links in the
import screen): `learning-path-example.md`, `learning-path-example.json`, `article-example.md`, `article-example.json`, `articles-bundle.zip`,
`programme-example.yaml`, `programme-package.zip`, `product-package.zip` (now with a free
sample under `samples/`), `quotes-example.csv`, `affirmations-example.csv`,
`quotes-example.json`, `newsletter-example.md`, `page-example.md`. Every template imports
cleanly (tested). Lesson Markdown supports `::: key_points`, `example`, `exercise`,
`checklist`, `further_reading`, `download` and `audio` (the last two reference files of the
course's product, so they are added in the CMS after linking a product, or appear in
exports of such courses).

## Tests

- Backend Studio tests: `test_imports_*.py`, `test_bulk_publishing.py`,
  `test_exports_roundtrip.py`, `test_studio_tools.py`, `test_audio_lessons.py`,
  `test_product_samples.py`, **`test_learning_paths.py`** (creation, ordering, duplicates,
  stages, readiness, scheduling, unpublished/archived programmes, permissions, derived
  progress, optional programmes, premium access not granted, removal confirmation, import
  preview/commit/undo, export round trip, missing/duplicate references) and
  **`test_content_templates.py`** (every starter creates an independent draft, nothing
  published or sent, placeholder safety and publication blocking, private/shared ownership,
  versions, archive, permission-limited types, invalid packages, save-as stripping prices and
  files, export/import); migration tests for `a4d7e2c9b630` and `c5e1f7a2b948`.
- Full suites on CI (phase 2 PR): PostgreSQL 16 — 1,714 passed; SQLite + lint — 1,710 passed.
- Frontend: 783 tests incl. `LearningPathsTemplates.test.jsx` (curriculum reorder by
  keyboard, add once, save order, removal confirmation, readiness, use template with
  placeholders, save as template) and `components/learningPaths` (prerendered directory and
  path, canonical and ItemList structured data, noindex while empty, 404, sign-in to start).
- Deployment scripts: ShellCheck clean; simulated production (PR #24 layout, checkout owned
  by the service user, the 64-character Phase 1 override and its state record, a GitHub-style remote, separate `.env`/`.worker.env`, quoted and
  whitespace-padded values): full deployment, rollback to `dfd52b8`, automatic restore after
  a failed build, pre-check refusal with nothing changed.
- Known unrelated flakes: `test_social_publishing.py::test_pinterest_oauth_…` (one of two
  CI runs) and a toast timer after test teardown (fixed in `Notifications.jsx`).

## Database migrations

| Revision | Change | Reversible |
| --- | --- | --- |
| `c5e1f7a2b948` | + `learning_paths`, `learning_path_topics`, `learning_path_items`, `learning_path_enrollments`, `content_templates`; `content_imports.kind` + `learning_path` | Yes. Downgrade drops the five tables (paths, path starts and saved templates are lost; course data untouched) and removes learning-path rows from the import history. |
| `a4d7e2c9b630` | + `content_imports` (kinds: article, programme, product, quotes, newsletter, page); + `product_samples`; + `courses.format` (default `course`) | Yes. Downgrade drops all three: import history, sample records and non-"course" formats are lost; imported drafts remain. |

Single head `c5e1f7a2b948` (not run anywhere yet). `a4d7e2c9b630` is live on production and staging.

## Known issues / decisions

- **Pillow 13.0.0 — CVE-2026-137940 / GHSA-rr9w-vmjp-9cg9, no fixed release (13.0.0 is
  the latest).** The flaw is in ImageMath's integer divide/modulo (`INT32_MIN / -1` crashes
  the process). Residual risk here is low: the application never uses ImageMath (enforced
  by `test_application_code_never_uses_pillow_imagemath`) and TIFF uploads are refused
  before decoding, so a crafted image can't reach the vulnerable code. The CI dependency
  check stays red on purpose (not suppressed) until Pillow publishes a fix; then bump the
  pin and re-run CI.
- `mode: update` imports (changing existing records) stay refused on purpose, so learner
  progress, live pages and prices are never overwritten by a package.
- Audio playback uses the download grants: each play is a "delivery" and counts once per
  retry window against the product's download limit (the product's own, else the
  store-wide setting; leave it empty for course products with audio); long seeks inside one link are capped by `DOWNLOAD_LINK_MAX_RANGE_REQUESTS`.
- Samples appear on the static product page after the next site build.
- Not in this release (deliberately): learning path bundle pricing, automatic enrolment,
  path certificates, page "save as template" (pages use the starter or an empty template),
  and `mode: update` imports.

## Outstanding

1. Owner: review the phase 2 PR, approve the release; then run the SHA-pinned production
   command from the PR comment (see DEPLOYMENT.md) and the CMS checks.
2. Later, if wanted: selling a whole learning path (commerce: bundle entitlements), path
   certificates, newsletter Markdown export as a file.

## Continue from here

```bash
git fetch origin && git switch claude/tpa-learning-paths-templates
cd backend && python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest tests/test_imports_*.py tests/test_bulk_publishing.py \
  tests/test_exports_roundtrip.py tests/test_studio_tools.py tests/test_audio_lessons.py \
  tests/test_product_samples.py tests/test_learning_paths.py tests/test_content_templates.py \
  tests/test_migrations.py
cd ../frontend && npm ci && npx vitest run src/admin/PublishingStudio.test.jsx \
  src/admin/LearningPathsTemplates.test.jsx src/components/learningPaths
```

New importers plug into `backend/app/services/imports/engine.py` (`register()`; implement
`parse`, `check_slug`, `commit`, `undo_problem`, `undo`) and appear automatically in the
Studio import screen through `/admin/imports/kinds`. Add the kind to
`models/imports.py:IMPORT_KINDS` (check constraint; needs a migration if new).
