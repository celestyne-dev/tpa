# Quotes & Daily Inspiration Studio: architecture

## Data model (migration `d8f3a6b1c274`)

| Table | Purpose |
| --- | --- |
| `quote_terms` | Categories (35), emotional themes (20) and affirmation categories (15), all kept apart from editorial topics. `kind` is `category`, `emotion` or `affirmation`. Has SEO fields, an introduction, an image, a position, `index_approved` and `noindex`, plus links to editorial topics (`quote_term_topics`). |
| `quotes` | One quote, affirmation or reminder per row. Holds the text and type (8 types), language, author and designation, attribution, source fields, verification, rights, review and approval, workflow status, flags (featured, daily-eligible, social, downloads, indexable), reflection, journal prompt, image and alt text, audio URL with transcript, social caption and hashtags. Also stores the duplicate fingerprint, normalised text and SimHash, and `lock_version` for edit conflicts. |
| `quote_revisions` | Snapshot taken on every save, with restore. |
| `quote_term_links`, `quote_tags` | Quote ↔ term and quote ↔ tag links. |
| `collection_quotes` | Index of which collection (an article with `content_type = 'quotes'`) uses which quote. Source is `block` or `extracted`. |
| `quote_links` | "Recommended next steps" from a quote, collection or term to an article, product, course, learning path or collection. Only published targets are ever shown. |
| `daily_quotes` | Scheduled Quote of the Day and Affirmation of the Day, one per kind and date. |
| `quote_saves`, `quote_boards`, `quote_board_items` | A signed-in customer's saved quotes and private boards. |
| `quote_image_templates` | Image Studio designs: a validated JSON design with no code. |
| `quote_image_jobs`, `quote_image_job_items` | Bulk graphics jobs and their items (quote × size × format). |
| `quote_images` | Graphics saved to the Media Library. Each one counts as a media usage. |
| `quote_events_daily` | Anonymous daily counters for copy, share, download, save and similar actions, per quote. |
| `quote_social_drafts` | Social post drafts. Queuing one is an explicit admin action. |

The migration also rebuilds `ck_content_imports_kind_valid` so it accepts `quote_library` and `daily_schedule`. Its downgrade deletes import rows of those kinds first.

Collections stay article bodies. The block `{"type": "quote_list", "items": [{"quote_id", "highlight"}]}` references library quotes, and numbering runs continuously across lists and is worked out at render time. The legacy `list` block still renders.

## Services (`backend/app/services/quotes/`)

- `text.py`: normalisation, SHA-256 fingerprint, 64-bit SimHash of word bigrams, slugs.
- `library.py`: create, update, review, publish, schedule, archive, restore, duplicate and delete. It also checks duplicates and enforces the rules in `clean()`:
  - Text written by TPA is attributed to TPA.
  - "Public domain" requires the quote to be verified.
  - Audio requires a transcript.
  - Downloads and social use require reviewed, approved rights.
  - Third-party quotes can't be published until the review is done.
- `collections.py`: `quote_list` validation, sync, expansion, and a read-only analysis plus extraction package for legacy collections.
- `terms.py`, `public.py`, `daily.py`, `saves.py`, `links.py`, `home.py`, `social.py`: taxonomy, public payloads, daily rotation, saved quotes, recommendations, configurable hub sections and social drafts.
- `events.py`: anonymous counters. They follow the same consent, DNT/GPC and bot rules as page views.
- `quality.py`: editorial quality report, near-duplicate pairs, author list, and a link checker with SSRF protection (public IPs only, no redirects, at most 25 URLs).
- `exports.py`: CSV, JSON, Markdown and ZIP. CSV cells are protected against formula injection.
- `images/presets.py`, `images/render.py`, `images/jobs.py`: 12 presets and the design schema; a deterministic Pillow renderer whose text fitting never truncates (it raises `DoesNotFit`); jobs, quotas, retention, ZIP downloads and Media Library saves.
- `imports/quote_library.py`: importers for `tpa.quote-library/1` and `tpa.daily-schedule/1`. They create drafts only, reuse duplicates, and support undo.

### Daily content

- Timezone setting `quotes.daily.timezone`, default `Africa/Nairobi`.
- When a day has nothing scheduled, the fallback is a stable rotation over eligible published items. It skips anything shown within the last `repeat_days` days (default 60), or shows nothing when the fallback is set to `none`.
- `publish_due_scheduled` queues one site rebuild per local day when the day changes. That keeps prerendered pages current, and the API always returns the live answer.

### Image jobs

- Jobs run in short API steps (`POST …/image-jobs/<id>/run`, at most 4 seconds or 6 items per step) while the page is open, or with `flask quotes run-image-jobs`.
- Items are claimed with a conditional update, so two runners never render the same item.
- Output goes to private media storage under `quote-images/job-<id>/`. It is kept for `QUOTE_IMAGE_JOB_RETENTION_DAYS` days (default 14) within a quota of `QUOTE_IMAGE_STORAGE_MB` (default 1024).
- Limits: 200 quotes, 5 sizes and 600 items per job, and 3 active jobs at a time.
- Files are only ever returned to an authorised admin. Nothing is public until an admin saves an image to the Media Library.

## Admin API (`/api/v1/admin/quotes-studio/…`, existing article permissions)

```
overview · quality · quality/check-links · authors · analytics
quotes · quotes/check · quotes/bulk · quotes/<id> · quotes/<id>/revisions · quotes/<id>/<action>
link-targets · collections/<id>/links · collections/<id>/analysis · collections/<id>/export.<fmt> · extraction
terms · terms/reorder · terms/<id> · terms/<id>/links · terms/<id>/<action>
daily · daily/entry · daily/move · daily/fill · daily/settings
home/<page> · export/<what>
images/options · images/preview · images/templates · images/templates/import
images/templates/<ref>/export · images/templates/<id> · images/templates/<id>/<action>
image-jobs · image-jobs/<id> · image-jobs/<id>/download.zip · image-jobs/<id>/items/<item>/file · image-jobs/<id>/<action>
social-drafts · social-drafts/<id> · social-drafts/<id>/<action>
```

Permissions:

- Article permissions (`articles.view`, `create`, `edit_any` / `edit_own`, `submit_review`, `approve`, `publish`, `unpublish`, `archive`, `delete`, `view_revisions`, `restore_revisions`) cover quotes.
- `topics.manage` covers the taxonomy. `seo.manage` covers index settings.
- `media.upload` covers saving graphics. `social.publish` covers queuing social drafts. `analytics.view` covers analytics.
- No new permissions were added.

Imports use the existing `/admin/imports/preview|commit|undo` endpoints with the kinds `quote_library` and `daily_schedule`.

## Public API (`/api/v1/…`)

```
quote-library/search · quote-library/suggest · quote-library/home/<quotes|affirmations>
quote-library/terms/<kind> · quote-library/terms/<kind>/<slug> · quote-library/quotes/<slug>
quote-library/daily · quote-library/slugs · analytics/quote-event
account/quotes/saved · account/quotes/saved/merge · account/quotes/saved/<ref>
account/quotes/boards · account/quotes/boards/<id> · account/quotes/boards/<id>/items
```

Public responses contain only published quotes and published link targets. They never include reviewer notes, editorial notes, private files or customer data. Account endpoints need a signed-in customer and only ever see that customer's own data.

## Public routes

| Route | Indexing |
| --- | --- |
| `/quotes` (hub with configurable sections, search, filters and `?p=` pagination) | indexable |
| `/quotes/<collection>` (table of contents, "Share this collection", resources) | as before |
| `/quotes/topics/<slug>`, `/quotes/emotions/<slug>` | indexable only when the term is active, approved for indexing, not marked noindex, has no external canonical and has at least one published quote |
| `/quotes/q/<slug>` (permalink) | `noindex` unless the quote is approved and marked indexable |
| `/affirmations`, `/affirmations/<slug>` | as for terms |
| `/account/saved-quotes` | private, `noindex` |

Prerender covers term pages with published quotes, `/affirmations` and every published permalink. The sitemap lists only indexable pages.

## CMS pages (`/admin/quotes-studio/…`)

Overview · All quotes · Quote collections (the existing collection editor, now with the Quote Studio panel and the *Library quotes* block) · Affirmations · Categories & themes · Authors & sources · Daily content · Image Studio · Image jobs · Import & export · Editorial quality · Analytics · Quotes pages (hub section settings) · Quote editor (with recommendations, social drafts and revisions).

Quote Studio also connects to:

- The newsletter editor (*Insert quote*).
- The Publishing Studio calendar (quotes, daily entries and social drafts).
- Publishing Studio import shortcuts.
- The homepage and sidebar section types `daily_inspiration` and `quote_cards`.
- The customer dashboard (Daily inspiration card, *Saved quotes* tab).

## Security and privacy

- Nothing runs user code. Designs are validated JSON (colours, fonts from a fixed list, numbers in range). Fonts are bundled OFL files; no remote font, image or script is fetched.
- Uploads go through the existing Media Library validation.
- ZIP imports reject path traversal, links and oversized members (existing package rules).
- CSV exports prefix cells that start with `= + - @`, tab or carriage return.
- Exports contain quotes and settings only. They never contain users, customers, emails or private product files.
- Analytics are anonymous daily counts with no user ID, IP or search text. Search terms are never stored.
- Saved quotes for guests stay in the browser (`tpa:saved-quotes`, listed in the cookie policy). For signed-in customers they are stored per customer and erased when the customer is anonymised.
- The link checker refuses private, loopback and link-local addresses and does not follow redirects.
- Social drafts are never posted automatically. Nothing sends email.
