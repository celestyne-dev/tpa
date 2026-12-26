# Quotes & Daily Inspiration Studio: progress, audit and results

- **Branch:** `claude/tpa-quotes-studio`, from `main` at `f239fc5` (production: PR #26, database `c5e1f7a2b948`).
- **Status:** built and tested. Not merged and not deployed.

## Audit: problems found and how they were fixed

| # | Found in the baseline | Fix |
| --- | --- | --- |
| 1 | `/quotes` search matched only collection titles and excerpts, never the quotes themselves | Library search over quote text, author, categories, themes and tags, with filters and sorting |
| 2 | Pagination disappeared as soon as a filter was applied | Search results page with `?p=`; filters and page are kept in the URL |
| 3 | Imports flattened quotes into list text, so a quote had no identity | Quotes are records. Collections reference them with the `quote_list` block, and legacy lists can be analysed and extracted |
| 4 | Pull quotes were truncated at 400 characters | Full text is kept. The image renderer never truncates; text that doesn't fit is reported instead |
| 5 | The collection CSV export took any list item as a quote | Exports use the quote records |
| 6 | Attribution was inferred from " — " in a line | Explicit author, designation, verification and rights fields. Import parsing never invents an author |
| 7 | Duplicate detection scanned every article body | Fingerprint index plus SimHash near-duplicates |
| 8 | Quote categories reused editorial topics | A separate taxonomy (categories, emotional themes, affirmation categories), optionally linked to topics |
| 9 | Sharing worked at collection level only | Per-quote copy, share, save and download, plus permalinks (noindex by default) |
| 10 | Analytics counted page views only | Anonymous per-quote action counters under the same consent rules |
| 11 | Collection pages said "Share this article" | "Share this collection", plus a table of contents |
| 12 | The CSV export had no formula-injection protection | `csv_cell()` prefixes risky cells |
| 13 | `/api/v1/health` showed an outdated release: deployments never set `TPA_RELEASE` | The deployment writes `TPA_RELEASE=<sha12>` into the per-unit override and checks `/health` |
| 14 | Found while building: graphics of quotes whose rights weren't approved could be saved to the public Media Library | Media Library saves require rights that allow downloads or social use and an approved review. Otherwise the file stays in the private job with a warning |

## Final corrections before merge (2026-12-26)

Requested after the PR #27 review:

| # | Correction | Result |
| --- | --- | --- |
| 1 | Background image generation | A dedicated worker service (`tpa-production-quote-images`) replaces page-driven steps; the `/run` endpoint is gone. It provides leases (no duplicate renders), crash and restart recovery, a per-image time limit, back-off retries, cancellation mid-render, and pause and resume on the quota or disk floor (checked before every file). Hourly clean-up and rights reconciliation run in the worker. systemd caps CPU, memory and I/O. The deployment creates the unit and the rollback removes it. See [WORKER.md](WORKER.md). |
| 2 | Portrait images cropped | Images keep their shape. Portrait and square collection images are shown whole at a readable size. Cards and galleries use `object-cover` only when the image is close to the frame's shape, and `object-contain` otherwise. There is no universal landscape crop. |
| 3 | Edits to a published quote reset approval while the quote stayed public | Confirmed. Fixed with **proposed changes**: the live version stays the last approved one until an approver applies the change. There is also one live condition (published, approved, due, and for third-party quotes reviewed with rights) for every public surface. Withdrawing approval or breaking a publishing rule takes a quote off the site. Scheduled quotes are checked again when due. |
| 4 | Image rights lifecycle | Graphics are withheld from public storage when rights are revoked, approval is withdrawn, the attribution is disputed, or the quote is unpublished or archived. They are reinstated when the quote qualifies again. Direct URLs then return 404. Job files and ZIPs re-check rights. Restricted content can't be rendered. Shared assets are never changed or deleted, and the quality report lists them. |
| 5 | Large batches | A test imports 365 fictional originals (with in-file and library duplicates), bulk-publishes 200 and renders a 600-image multi-size job. A measured run used the real worker process next to the running API (below). Import previews now list every row with a warning, and the save button counts every row, even in large files. |
| 6 | Full verification and Pillow | See the test results below. Pillow has no fixed release yet; see "Pillow advisory". |
| 7 | Deployment readiness | The scripts handle the worker unit. `TPA_RELEASE` is verified through `/health` and the worker's heartbeat. The rehearsal was rerun, including worker failure scenarios ([DEPLOYMENT.md](DEPLOYMENT.md)). |

Also found and fixed during the corrections:
- The `QUOTE_IMAGE_*` settings were never read from the environment, so they always used their defaults. They are now wired into the configuration.
- A worker killed mid-render was recovered only at start-up or hourly. Leases are now recovered every 30 seconds.
- Import previews hid rows beyond the first 200, including their warnings, and the save button counted only the rows listed.

## What was built (all 8 phases)

1. **Library:**
   - Records with 8 content types, attribution, verification, rights, review and workflow, revisions, scheduling and bulk actions.
   - 70 reference terms.
   - Collection references, legacy extraction, duplicates and the quality report.
2. **Public:**
   - Redesigned `/quotes` hub with configurable sections.
   - Quote cards with copy, share, save and download.
   - Search with filters and pagination; topic and emotion pages; permalinks.
   - `/affirmations`.
   - Saved quotes (guest in the browser, signed-in in the account) and private boards.
   - Collection page improvements.
3. **Image Studio:**
   - Local Pillow renderer, 12 presets and editor controls.
   - Five standard sizes plus custom sizes; PNG, JPEG and WebP.
   - Bulk jobs with retry, ZIP downloads and a quota.
   - Media Library usage tracking; rights-gated public use.
4. **Daily content:**
   - Quote of the Day and Affirmation of the Day in Africa/Nairobi time, with fallback rotation and a no-repeat window.
   - CMS sections and a dashboard card.
   - Newsletter *Insert quote* and social drafts. Nothing is sent or posted automatically.
5. **SEO, analytics, resources:**
   - Sitemap entries for indexable pages only; noindex rules.
   - Anonymous counters.
   - Recommended next steps (published targets only).
6. **Quotes Studio CMS:**
   - 13 sections plus the quote editor, and a collection panel.
   - Import and export (2 new formats, 12 samples).
   - Calendar and newsletter integration.
7. **Security and tests:** see below and [ARCHITECTURE.md](ARCHITECTURE.md#security-and-privacy).
8. **Documentation and deployment:** this folder, plus `deploy/quotes-studio/` with SHA256SUMS.

## Test results (final corrections, 2026-12-26, development workspace)

| Check | Result |
| --- | --- |
| Backend, full suite (SQLite) | 1817 passed, 17 skipped, 1 failed: `test_env_example_documents_every_setting_the_config_reads` (the five new `QUOTE_IMAGE_*` settings were missing from `backend/.env.example`). Fixed, and that test module was rerun: 32 passed, 2 skipped. The CI run on the final commit covers the whole suite again |
| Backend, Quotes Studio tests | `test_quotes_studio.py` 41 passed; `test_quotes_studio_lifecycle.py` 26 passed (the 365-row / 600-image test included) |
| Migration up / down / up on local PostgreSQL 16 | passed: the new columns are present, no quote tables remain after the downgrade, and it upgrades again |
| Frontend, full vitest suite | 813 passed (65 files) |
| `ruff check`, `ruff format --check`, Prettier `--check` | clean |
| ESLint | 0 errors (11 pre-existing warnings) |
| Production build + prerender against a local API (365 extra fictional quotes) | 321 pages + 404; permalinks `noindex, nofollow`; the collection's portrait image is prerendered whole (`data-orientation="portrait"`) |
| Deployment scripts: rehearsal, `shellcheck -S warning`, `systemd-analyze verify` on the generated unit | see [DEPLOYMENT.md](DEPLOYMENT.md#sandbox-rehearsal-2026-12-26-final-scripts) |
| Visual check (collection with portrait image at 1440 and 390, hub, Image jobs with 600 images, quote list, editor with a proposal at 1440 and 390) | no horizontal overflow; portrait graphic shown whole with its text, illustrations and branding |
| CI on PR #27 (commit 5f6d89a, the same code as the final commit, which changes only this table) | backend SQLite + lint, backend PostgreSQL 16, frontend, build + prerender, CodeQL: passed. Dependency check: fails only on the Pillow advisory below (not suppressed); npm audit and the secret scan pass |

## Measured batch run (real worker process next to the running API)

This was run in the development workspace (2 CPU cores, SQLite, the Flask development server) with fictional quotes only. The worker ran at `nice 10` without the production CPU cap.

| | |
| --- | --- |
| Import of 365 rows (CSV): preview / commit | 0.43 s / 2.27 s. 365 drafts. The preview listed 200 rows and said that the other 165 have no problems |
| Bulk approve + publish of 200 quotes | 2.32 s |
| Job | 200 quotes × 3 sizes (1080×1350, 1080×1080, 1080×1920), PNG, saved to the Media Library: 600 images, 672 MB |
| Interruptions | SIGTERM after 150 images (exit 0; nothing left "processing"); SIGKILL after ~400 (1 image left "processing", recovered automatically when its lease expired, rendered on its 2nd attempt) |
| Result | completed: 600 done, 0 failed, none duplicated; total about 17 minutes (about 1.6 s per image) |
| ZIP download | 601 files (600 images + manifest), integrity check passed, streamed from a temporary file |
| Public API latency during rendering (1,780 samples) | median 48.7 ms, p95 83.6 ms, max 387 ms (without the worker: median 46.3 ms, p95 55.7 ms) |
| Admin API latency during rendering | median 6.7 ms, p95 11.4 ms |

In production the unit's `CPUQuota=50%` roughly halves the worker's speed. That keeps the API's share of the CPU, at the cost of a 600-image job taking about half an hour.

## Pillow advisory (CVE-2026-137940 / GHSA-rr9w-vmjp-9cg9)

- **Status on 2026-12-26:** no fixed release. Pillow 13.0.0, which we pin, is the latest. The fix is merged upstream and planned for Pillow 13.1.0, expected around 2 January 2027. The dependency check in CI keeps failing on purpose: it is **not suppressed**.
- **What it is:** an integer division or modulo in `PIL.ImageMath` on mode-"I" images (INT32_MIN ÷ −1) can crash the process. It is rated medium (CVSS 4.7, local).
- **Our exposure:** the application never calls `ImageMath` (checked by searching the code). The Image Studio renders only from our own text and bundled fonts. Uploaded images go through the Media Library's existing validation and conversion, which doesn't use `ImageMath`.
- **Worst case if it were reachable:** a crash of one worker process. systemd restarts it, and the image worker's lease puts the image back in the queue.
- **To do:** when 13.1.0 is published, update `backend/requirements.txt`, run the suites and remove nothing else. The check will pass again by itself.

## Known limitations

- Graphics that were withheld can still exist in visitors' browser caches. The media URLs are cached as immutable for a year, and an already downloaded file can't be recalled. New visitors get 404.
- A graphic that unrelated content also uses is never withheld automatically. Editors see it in **Editorial quality** and replace it in that content first.
- The image worker processes one image at a time per worker. More than one worker can run safely (leases), but the unit starts one.
- Audio is a URL plus transcript; the Media Library stores images only.
- "Share" counts clicks on a share button; a completed share can't be confirmed.
- The link checker checks up to 25 links per run and never follows redirects.
- Production starts with the reference taxonomy only. Quotes, affirmations and schedules must be written or imported, then reviewed. No demonstration content is seeded.
- The CMS has 13 Quotes Studio sections plus the quote editor. Social drafts and recommendations live inside the editor, and daily settings live on the Daily content page.
