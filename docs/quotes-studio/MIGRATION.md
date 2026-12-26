# Migration `d8f3a6b1c274_quotes_studio`

- **Down revision:** `c5e1f7a2b948` (production since PR #26).
- The migration has not been applied anywhere outside development, so the corrections before merge (leases, proposed changes, withheld graphics) are part of this one revision. There is no second migration.
- **Type:** additive. It creates new tables and seeds reference terms. No existing column, row or table is changed, except the check constraint on `content_imports.kind`, which is widened.

## Upgrade

1. Creates 18 tables:
   - `quote_terms`, `quotes`, `quote_revisions`, `quote_term_links`, `quote_term_topics`, `quote_tags`.
   - `collection_quotes`, `quote_links`, `daily_quotes`.
   - `quote_saves`, `quote_boards`, `quote_board_items`.
   - `quote_image_templates`, `quote_image_jobs`, `quote_image_job_items`, `quote_images`.
   - `quote_events_daily`, `quote_social_drafts`.
   - `quotes` includes `pending_changes`, `pending_by_id` and `pending_at` (proposed changes to a live quote). `quote_image_job_items` includes the worker lease (`lease_owner`, `lease_expires_at`), `next_attempt_at` and `bytes_written`, plus the `processing` status. `quote_image_jobs` includes the `paused` status. `quote_images` includes `withheld_at` and `withheld_reason`.
   - Each table has its indexes, check constraints and foreign keys. Foreign keys to `articles`, `media_assets`, `users`, `customers` and `topics` use `SET NULL` or `CASCADE`, so deleting an article, image or customer never fails because of quotes.
2. Rebuilds `ck_content_imports_kind_valid` so it also accepts `quote_library` and `daily_schedule`.
3. Inserts the reference taxonomy: 35 categories, 20 emotional themes and 15 affirmation categories. These are labels only. **No quotes, affirmations, collections, schedules or other demonstration content are inserted.**

## Downgrade

The downgrade deletes `content_imports` rows of the two new kinds, restores the old constraint and drops the 18 tables.

Downgrading destroys every quote, schedule, saved quote and graphics record created since the upgrade. **The deployment and rollback scripts never downgrade.** The previous code (f239fc5) runs correctly on the upgraded schema because it never reads the new tables.

## Verified

| Check | Result |
| --- | --- |
| SQLite: `tests/test_migrations.py` (chain, HEAD, reversibility of `d8f3a6b1c274`) | passed |
| PostgreSQL 16 (local): upgrade `c5e1f7a2b948 → d8f3a6b1c274`, terms 35/20/15, downgrade to `c5e1f7a2b948` (0 quote tables left), upgrade again | passed |
| PostgreSQL 16 in CI: full backend suite (PR #27, commit 500ca6c) | passed |

## Runtime settings

None are required; the defaults are below.

| Variable | Default | Meaning |
| --- | --- | --- |
| `QUOTE_IMAGE_STORAGE_MB` | 1024 | Quota for private Image Studio job files (checked before every file) |
| `QUOTE_IMAGE_MIN_FREE_MB` | 2048 | Jobs pause when free space on the media volume would drop below this |
| `QUOTE_IMAGE_JOB_RETENTION_DAYS` | 14 | Finished job files are deleted after this many days (by the worker, hourly) |
| `QUOTE_IMAGE_ITEM_SECONDS` | 60 | Time limit for rendering one image |
| `QUOTE_IMAGE_LEASE_SECONDS` | 180 | How long a worker's claim on an image lasts (at least the time limit + 30 s) |
| `TPA_RELEASE` | (set by the deployment) | Commit shown by `/api/v1/health` |

Daily content settings (timezone Africa/Nairobi, fallback, repeat window) live in the CMS, under SiteSetting `quotes.daily`.
