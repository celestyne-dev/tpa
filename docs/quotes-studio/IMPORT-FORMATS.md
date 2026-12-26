# Quote library import and export formats

Imports go through **Publishing Studio › Import** (or **Quotes Studio › Import & export**). The flow is preview, then commit, then undo if needed.

The preview lists the first 200 items and every later item with a warning or a problem, so nothing that needs attention is hidden in a large file. The save button counts all items, including those not listed.

Every imported quote is created as a **draft**. Nothing is published, scheduled for a website page or posted by an import. A quote whose text matches an existing one (same fingerprint), or whose `external_id` is already known, reuses the existing record instead of creating a duplicate. The preview lists those matches and any near-duplicates.

## 1. Quote library: `tpa.quote-library/1` (kind `quote_library`)

Accepted as CSV, JSON, Markdown (a collection), or ZIP (a collection or quotes JSON plus `images/`).

### CSV columns

| Column | Notes |
| --- | --- |
| `external_id` | Your stable ID (e.g. `tpa-2027-q001`). Re-importing reuses the record. |
| `text` | Required. Exactly as written, without quotation marks. |
| `content_type` | `tpa_original`, `attributed`, `affirmation`, `daily_reminder`, `reflection`, `journal_prompt`, `encouragement` or `message`. |
| `author` | Leave empty when unknown. Never guess. "Think Positive Always" marks the quote as TPA's own writing. |
| `author_designation` | `original`, `attributed`, `disputed`, `unknown` or `tpa`. |
| `source`, `source_url`, `source_date` | Optional. The date can be `YYYY`, `YYYY-MM`, `YYYY-MM-DD`, `c. 1850` or `1990s`. |
| `verification_status` | `unverified` (default for third-party quotes), `verified`, `disputed` or `not_applicable`. |
| `rights_status` | `not_established` (default), `tpa_original`, `licensed`, `permission_granted`, `public_domain_verified`, `attribution_required` or `restricted`. An import never sets public domain unless the quote is verified. |
| `categories`, `emotional_themes`, `affirmation_categories` | Slugs or names separated by `\|`. |
| `tags` | Existing tag names, separated by `\|`. |
| `reflection`, `journal_prompt` | Optional text. |
| `featured`, `daily_eligible`, `allow_social`, `allow_downloads` | `true`/`false`. Social use and downloads also need approved rights. |
| `image_file`, `image_alt` | An image inside the ZIP, and alt text that describes the design. |
| `image_template` | A preset key; graphics are generated after the import. |
| `daily_date`, `daily_kind` | Optionally schedule the quote (`quote` or `affirmation`). |
| `collection`, `collection_slug` | Optional collection the quote belongs to. |
| `review_note` | Added to the verification notes. |

### JSON

```json
{"schema": "tpa.quote-library/1", "kind": "quotes", "on_duplicate": "reuse",
 "defaults": {"language": "en"}, "items": [{"external_id": "…", "text": "…", "categories": ["…"]}]}
```

JSON can also hold `"collections": [{"title", "slug", "excerpt", "intro", "items"}]`. Each one becomes a draft collection that references the imported quotes. A collection exported from Quotes Studio carries `body` instead of `items` and imports back exactly.

Other accepted fields:

- `attribution`, `language` and `verification_notes`.
- `image` as `media:<id>`, for an existing Media Library image.
- `collection_link`, to add the quote to an existing collection.
- `on_duplicate: "create"`, to create a new draft even when the quote already exists.

Statuses and publication dates in files are ignored. Missing categories are reported, never created. Undo removes the drafts an import created, as long as nobody has edited or published them since.

### Markdown collection

Front matter with `schema: tpa.quote-library/1`, `title`, `slug` and `excerpt`. Then:

- Paragraphs become the introduction and reflections.
- `##` headings become sections.
- Numbered lines of the form `1. Text — Author` become quotes.

The attribution may be followed by a source (`— Author, Source`). A line with no attribution is imported with no author, never a guessed one. Images are allowed between groups.

## 2. Daily schedule: `tpa.daily-schedule/1` (kind `daily_schedule`)

CSV columns `date,kind,quote,note`, or JSON:

```json
{"schema": "tpa.daily-schedule/1", "replace": false,
 "entries": [{"date": "2027-01-01", "kind": "affirmation", "quote": "ext:tpa-2027-a001"}]}
```

`quote` takes `ext:<external_id>`, `id:<n>`, a slug or a public ID. A date that already has an item of that kind is reported and left unchanged unless `"replace": true`. Undo restores whatever a replaced entry held before.

## 3. Image Studio

- **Design template** (`tpa.quote-image-template/1`): a JSON design (preset, colours, fonts from the bundled list, layout numbers). It contains no code, and it can be exported and re-imported from Image Studio.
- **Bulk graphics CSV** (`quote-images-bulk.csv`): a quote library import whose rows set `image_template` (a preset key) and `image_alt`. After the commit, an Image Studio job is created for each preset, but only for quotes whose rights and approved review already allow graphics. New drafts don't qualify, so make their graphics in Image Studio after approval. The background worker renders the job.

## Sample templates (12)

Download them from **Quotes Studio › Import & export** or **Publishing Studio › Import**:

| File | Purpose |
| --- | --- |
| `quote-library-quotes.csv` / `.json` | TPA-original quotes with categories and themes |
| `quote-library-affirmations.csv` / `.json` | Affirmations by affirmation category |
| `quote-library-collection.md` | A Markdown collection |
| `quote-library-collection.zip` | A collection JSON with an image |
| `quote-library-emotion-collection.json` | A collection organised by emotional theme |
| `quote-library-tpa-originals.json` | Original TPA writing |
| `daily-quote-schedule-2027-01.csv` | A January Quote of the Day schedule |
| `daily-affirmation-schedule-2027-01.json` | A January Affirmation of the Day schedule |
| `quote-images-bulk.csv` | Bulk graphics |
| `quote-image-template.json` | A design template |

Every sample contains only original TPA writing. None of them includes a third-party quotation or an invented attribution.

## Exports

**Quotes Studio › Import & export** offers the following:

- Quotes as CSV or JSON. JSON can be re-imported with the same format.
- Collections as JSON, Markdown or ZIP with images.
- The daily schedule as CSV or JSON.
- Design templates as JSON.

CSV cells beginning with `=`, `+`, `-`, `@`, a tab or a carriage return are prefixed with `'` so spreadsheets don't run them as formulas. Exports never include user, customer or subscriber data, editorial credentials, or private product files.
