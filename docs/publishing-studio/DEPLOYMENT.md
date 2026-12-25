# Publishing Studio — deployment (staging, then production) and rollback

**Nothing here has been run.** Claude did not deploy, migrate, restart services or touch
either database. The owner runs these on the VPS, staging first, and merges PR #24 only
after testing staging.

| Script (copy and paste as root) | What it does |
| --- | --- |
| [`deploy/publishing-studio/staging-deploy.sh`](../../deploy/publishing-studio/staging-deploy.sh) | Deploys `origin/claude/tpa-publishing-studio` to staging (`tpa-staging-api`, port 8100) |
| [`deploy/publishing-studio/production-deploy.sh`](../../deploy/publishing-studio/production-deploy.sh) | Deploys `origin/main` to production (`tpa-production-api`, `tpa-publish-worker`, port 8101) — only the tree that was tested on staging |
| [`deploy/publishing-studio/rollback-publishing-studio.sh`](../../deploy/publishing-studio/rollback-publishing-studio.sh) | Rolls either environment back (`TARGET=staging` or `TARGET=production`) |

Open a script on GitHub, press **Raw**, copy everything, then on the VPS run `sudo -i` and
paste. Optional before pasting: `EXPECTED_SHA=<sha from the PR #24 comment>` pins the
commit. The scripts stop at the first problem and ask for `YES` before the deployment, the
migration and (production) the final go-ahead.

## What changes

| | |
| --- | --- |
| Code | Studio branch on top of `main` (`d78fe78`, the PR #23 merge commit). Production today: `c4a4387` + the uncommitted `site_builder.py` fix (SHA-256 `7759c8d5…01ec`), whose committed form is `normalise_release_permissions()` |
| Database | One additive migration **`a4d7e2c9b630`** after `c3e9a5f17b42`: new tables `content_imports` and `product_samples`; new column `courses.format` (NOT NULL, default `course`). No existing row changes. Downgrade drops exactly these. |
| Python | PyYAML 6.0.5 (new), pypdf 7.2.0 (from Phase 0.1) — installed in a new virtualenv |
| Frontend | `npm ci` in the new checkout (axios 1.22.0, vite 8.3.8 from Phase 0.1) |
| Config | Optional: if the environment file sets `RESOURCE_FILE_FORMATS` explicitly, add `,mp3,m4a` to allow audio lessons. Large audio uploads also need nginx `client_max_body_size` ≥ `PRODUCT_FILE_MAX_MB`. |

## How the scripts work

1. **Discover, don't assume.** The checkout, environment file, virtualenv and owner are read
   from the systemd units; every `tpa-*` service running from that checkout (API, publish
   worker, timer services) moves with it. `/var/www/tpa` is never assumed.
2. **Refuse unsafe states**: staging and production sharing a checkout, database, media
   root, product-files root or site link; a database not at `c3e9a5f17b42`; a commit
   without the migration. Production additionally refuses unless `origin/main` has exactly
   the file tree deployed to staging (recorded in `/etc/tpa-studio/staging.state`) and the
   staging commit is part of `main` (PR #24 merged).
3. **Back up** to `/var/backups/tpa-studio-<env>-<time>/`: `pg_dump` (checked readable), the
   environment file, old commit, uncommitted diff, `site_builder.py` hash, media and
   product-file archives, unit definitions, the live site release.
4. **New checkout** `/var/www/tpa-<env>-studio-<sha7>` cloned from the old one; the old
   directory (with production's server-only fix) is not modified and is the rollback. New
   virtualenv, `npm ci` and a test build before anything is switched.
5. **New environment file** `/etc/tpa-studio/<env>-<sha7>.env` (mode 600): a copy of the
   live one with `FRONTEND_DIR` moved to the new checkout; data paths that defaulted to the
   old checkout are pinned, so media, product files and site releases stay where they are.
6. **Migrate** (additive) from the new code, then **switch** with systemd drop-ins
   (`/etc/systemd/system/<unit>.d/50-publishing-studio.conf`: working directory, environment
   file, `ExecStart` with the new paths). Every new path is verified before any drop-in is
   written.
7. **Smoke test**: API health (the code switch is reverted automatically if it fails), unit
   states, public pages, `/redirects.json` and `/prerender-manifest.json` (expect 403),
   release permissions (directories 755, files 644).

## Test on staging before approving PR #24

In the staging CMS (**Content › Publishing Studio**):

1. Imports: article (Markdown template), programme package, product package (draft,
   *coming soon*, private PDF + free sample), quotes CSV, newsletter, page. Each stays a
   draft; **Import history › Undo** removes it.
2. Exports: an article (Markdown/JSON), a quote collection (CSV), a course (**Export
   package**), a product (**Export package**); re-import one export.
3. **Bulk publishing**: select two drafts, **Check**, then publish or schedule with the
   confirmation; per-item results; audit log entry `content.bulk_published`.
4. **Publishing calendar** and **Media tools** (bulk alt text/credit, duplicate and unused
   report — nothing is deleted).
5. Learning: set a course format (Masterclass/Challenge…) and see the label on the course
   card and page; upload an MP3 to the course's product, add an **Audio** block to a lesson,
   and play it as an enrolled learner (it must not play when signed out).
6. Products: add a free sample on **Files**; it appears as "Try a free sample" only while
   the product is published; the paid file is still only in the buyer's library.
7. Existing content: articles, lessons, certificates, a premium download, redirects and the
   sitemap behave as before. Request a site build and check it succeeds.

## Rollback

```bash
sudo -i
TARGET=staging        # or production
# paste deploy/publishing-studio/rollback-publishing-studio.sh
```

It removes the drop-ins and restarts the units on the old checkout (always safe: the old
code ignores the new tables and column), then asks whether to downgrade the database to
`c3e9a5f17b42` (drops `content_imports`, `product_samples`, `courses.format`; import
history, sample records and course formats are lost, imported drafts stay) or restore the
pre-deployment dump, and whether to point the site back at the previous release. Media and
product files are never moved by the deployment; archives are in the backup folder.

Roll back if: API health fails, public pages, redirects or the sitemap regress, learners
can't open lessons, premium downloads fail, a site build fails, or a release has wrong
permissions.
