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

## Test results (all run on 2026-12-25 in the development workspace)

| Check | Result |
| --- | --- |
| Backend, full suite (SQLite) | 1792 passed, 17 skipped, 0 failed (exit 0; counted from the progress output) |
| Backend, Quotes Studio tests (`tests/test_quotes_studio.py`) | 41 passed |
| Migration up / down / up on local PostgreSQL 16 | passed |
| Frontend, full vitest suite | 809 passed (65 files) |
| `ruff check` / `ruff format --check` | clean |
| ESLint | 0 errors (11 pre-existing warnings) |
| Prettier `--check` | clean |
| Production build + prerender against a local API with sample data | 120 pages + 404; permalink `noindex, nofollow`; og:image 1080×1350; sitemap includes approved term pages |
| Deployment scripts: sandbox rehearsal and shellcheck | see [DEPLOYMENT.md](DEPLOYMENT.md#sandbox-rehearsal-2026-12-25) |
| Visual check at 360, 390, 768, 1024 and 1440 px (public and admin) | no horizontal overflow. Fixed: double numbering and inherited blockquote styling in collection lists, and cards stretching to row height |
| CI on PR #27 | SQLite + lint, frontend, build + prerender, CodeQL: passed. Dependency check: fails on `pillow 13.0.0` CVE-2026-137940 (ImageMath integer overflow, no fixed release yet; already failing on `main` since f239fc5; ImageMath is not used). Not suppressed. PostgreSQL 16 full suite: passed |

## Known limitations

- Image jobs run in short steps while the Image jobs page is open, or with `flask quotes run-image-jobs`. They don't run in the publishing worker, because its write access to `MEDIA_ROOT` is not verified on the VPS.
- Audio is a URL plus transcript; the Media Library stores images only.
- "Share" counts clicks on a share button; a completed share can't be confirmed.
- The link checker checks up to 25 links per run and never follows redirects.
- Production starts with the reference taxonomy only. Quotes, affirmations and schedules must be written or imported, then reviewed. No demonstration content is seeded.
- The CMS has 13 Quotes Studio sections plus the quote editor. Social drafts and recommendations live inside the editor, and daily settings live on the Daily content page, rather than in sections of their own.
