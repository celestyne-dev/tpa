# TPA Publishing Studio — progress and continuation notes

Single source of truth for the 2027 publishing modernisation. Update after each milestone.

## Branches and PRs

| Branch | Base | PR | State |
| --- | --- | --- | --- |
| `claude/tpa-phase0-baseline` | `main` | #23 | **Merged** with a merge commit: `main` = `d78fe78` (parents `8884ba5`, `115fdca`); `c4a4387` is an ancestor. |
| `claude/tpa-publishing-studio` | `main` | #24 | This work. The owner approved merging it and deploying straight to production (2026-12-25). |

Production: `c4a4387` + server-only `site_builder.py` fix. Database revision on staging and
production: `c3e9a5f17b42`. Staging was migrated to `a4d7e2c9b630` by the owner's staging
run (code and release restored afterwards; staging stays as is). Claude deploys nothing.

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

## Formats and templates

Templates are served from `backend/app/data/import_templates/` (download links in the
import screen): `article-example.md`, `article-example.json`, `articles-bundle.zip`,
`programme-example.yaml`, `programme-package.zip`, `product-package.zip` (now with a free
sample under `samples/`), `quotes-example.csv`, `affirmations-example.csv`,
`quotes-example.json`, `newsletter-example.md`, `page-example.md`. Every template imports
cleanly (tested). Lesson Markdown supports `::: key_points`, `example`, `exercise`,
`checklist`, `further_reading`, `download` and `audio` (the last two reference files of the
course's product, so they are added in the CMS after linking a product, or appear in
exports of such courses).

## Tests

- Backend Studio tests: `test_imports_articles.py`, `test_imports_programmes.py`,
  `test_imports_products.py`, `test_imports_quotes.py`, `test_imports_newsletters.py`,
  `test_imports_pages.py`, `test_bulk_publishing.py`, `test_exports_roundtrip.py`,
  `test_studio_tools.py`, `test_audio_lessons.py`, `test_product_samples.py`; migration
  upgrade/downgrade test for `a4d7e2c9b630`. Full suites (SQLite and PostgreSQL 16): see the
  latest CI run on PR #24.
- Frontend: `PublishingStudio.test.jsx` (12), `AudioLesson.test.jsx`,
  `CourseFormatLabels.test.jsx`, newsletter draft recovery, product samples; full suite 773
  passing; lint 0 errors (10 pre-existing warnings); Prettier clean.
- Deployment scripts: ShellCheck clean; against a simulated systemd/PostgreSQL/nginx layout
  (not the VPS): full staging deployment incl. release switch, rollback (backend + release),
  automatic revert on a readable protected file, refusal when both environments reach the
  same database through different URLs, and the explicit staging prerender API.

## Database migrations

| Revision | Change | Reversible |
| --- | --- | --- |
| `a4d7e2c9b630` | + `content_imports` (kinds: article, programme, product, quotes, newsletter, page); + `product_samples`; + `courses.format` (default `course`) | Yes. Downgrade drops all three: import history, sample records and non-"course" formats are lost; imported drafts remain. |

Single head `a4d7e2c9b630`. Not run on staging or production.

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
- **Learning paths** (sequences of courses) are not built: they need new tables, admin
  screens and a public page, and must not alter existing enrolments or certificates.
  Package imports refuse them with a clear message.
- Reusable templates: the downloadable package templates plus **Duplicate** (articles) and
  the page builder's duplicate cover this; saved in-CMS template libraries are not built.

## Outstanding

1. Owner: run the SHA-pinned production command from the final PR #24 comment (see
   DEPLOYMENT.md), then the CMS checks.
2. Learning paths (design first: path → ordered courses, progress derived from existing
   enrolments, no automatic access).
3. Saved content templates in the CMS; newsletter Markdown export.

## Continue from here

```bash
git fetch origin && git switch claude/tpa-publishing-studio
cd backend && python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest tests/test_imports_*.py tests/test_bulk_publishing.py \
  tests/test_exports_roundtrip.py tests/test_studio_tools.py tests/test_audio_lessons.py \
  tests/test_product_samples.py tests/test_migrations.py
cd ../frontend && npm ci && npx vitest run src/admin/PublishingStudio.test.jsx
```

New importers plug into `backend/app/services/imports/engine.py` (`register()`; implement
`parse`, `check_slug`, `commit`, `undo_problem`, `undo`) and appear automatically in the
Studio import screen through `/admin/imports/kinds`. Add the kind to
`models/imports.py:IMPORT_KINDS` (check constraint; needs a migration if new).
