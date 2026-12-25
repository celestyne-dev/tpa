# Publishing Studio — production deployment and rollback (phase 2)

**Nothing here has been run by Claude.** Phase 2 (learning paths and content templates) is
deployed only after the owner approves the release and the PR is merged with a merge commit.

## Baseline (live since the PR #24 deployment, 2026-12-25)

| | |
| --- | --- |
| Commit | `dfd52b8710e70794a6328067236cbe1dbcbcfba3` (merge of PR #24) |
| Checkout | `/var/www/tpa-production-studio-dfd52b8` (owned by `tpa-staging`) |
| Services | `tpa-production-api.service` (127.0.0.1:8101) and `tpa-publish-worker.service`, both `tpa-staging:tpa-staging`, switched by the Phase 1 override `"z" × 64 + "-publishing-studio.conf"` (named in `/etc/tpa-studio/production.state`) |
| Environment | `backend/.env` (API and worker), `backend/.worker.env` (worker only), `backend/.deploy-<unit>.env` (paths written by the PR #24 deployment) |
| Database | `tpa_production` at `a4d7e2c9b630` |
| Live release | `/var/www/tpa-production-site/releases/20261225-123251-job218` |
| Kept for rollback | `/var/www/tpa-production-seo-c4a4387` (PR #24's previous checkout), its releases |

Staging is not touched again (database `a4d7e2c9b630`, Basic authentication, configuration).

| Script | Use |
| --- | --- |
| [`deploy/publishing-studio/production-deploy.sh`](../../deploy/publishing-studio/production-deploy.sh) | Phase 2 production deployment. The SHA-pinned command block is in the PR comment. |
| [`deploy/publishing-studio/rollback-publishing-studio.sh`](../../deploy/publishing-studio/rollback-publishing-studio.sh) | Code + frontend rollback (`TARGET=production`). Never touches the database. |
| `deploy/publishing-studio/staging-deploy.sh` | Historical (PR #24 staging run). Do not run. |

## What changes

| | |
| --- | --- |
| Code | `main` with the phase 2 PR merged |
| Database | Additive migration `c5e1f7a2b948` after `a4d7e2c9b630`: tables `learning_paths`, `learning_path_topics`, `learning_path_items`, `learning_path_enrollments`, `content_templates`; `content_imports.kind` also accepts `learning_path`. No existing row changes. |
| Dependencies | Unchanged (new virtualenv and `npm ci` from the same lock files) |
| Configuration | Unchanged: every environment file is copied as is |
| Public site | New pages `/learning-paths` and `/learning-paths/<slug>` (prerendered; the directory is noindex until a path is published); "Learning Paths" link in the footer's Resources |

## How the script works (lessons from PR #24 included)

1. **Commit**: `APPROVED_SHA` must be a full SHA on `origin/main` that contains `dfd52b8`,
   migration `c5e1f7a2b948`, the Studio, learning paths and
   `normalise_release_permissions()`.
2. **Environment**: the checkout must be `/var/www/tpa-production-studio-dfd52b8` at
   `dfd52b8`, found by walking up from the effective `WorkingDirectory` to the repository
   root (so `safe.directory` always names the root, never `backend/`); both units must carry
   the Phase 1 override named by `DROPIN_NAME` in `/etc/tpa-studio/production.state` (the
   record must also say `NEW=` this checkout and `SHA=dfd52b8…`), and systemd must show it as
   the last override supplying the effective working directory; tracked files must match the commit (or the
   difference is confirmed and saved). Effective `EnvironmentFiles` are read from systemd
   after every drop-in and reset; values are parsed like systemd (unquoted values trimmed,
   quoted values kept verbatim). Isolation from staging: PostgreSQL server identity +
   database name, non-overlapping media, product-file, upload, release and `current`
   paths; product files outside public directories and nginx roots. **Pre-check**: the
   live site must pass every public check before anything changes.
3. **Backups** (`/var/backups/tpa-studio-production-<time>/`): verified `pg_dump`, verified
   media and product-file archives, every environment file with checksums, unit
   definitions, uncommitted diff, live release path. The Phase 1 record
   `/etc/tpa-studio/production.state` is kept as `production-before-<sha7>.state`, and Phase 1
   backups are never touched.
4. **New checkout** `/var/www/tpa-production-paths-<sha7>`, cloned in step 2 **from the GitHub
   remote** (the production checkout's `origin` URL, read only) as the checkout's owner, else
   root; the approved commit is verified there and checked out detached. The old checkout is
   never fetched into or changed. Untracked `.env` files are copied with owner and mode. New virtualenv; `npm ci`
   and compile as the service user; `backend/instance` writable.
5. **Environment per unit**: the drop-in resets `EnvironmentFile=` and lists the unit's own
   files in order (API: `.env`; worker: `.env`, `.worker.env`), then a fresh
   `.deploy-<unit>.env` (replacing PR #24's) with only paths: new `FRONTEND_DIR` and build
   manifest, `PUBLISH_API_URL=http://127.0.0.1:8101/api/v1`, today's data paths.
6. **Migration** `c5e1f7a2b948` as the service user with the new code.
7. **Switch**: a new override named with one more leading `z` than any existing override
   (on the VPS: `"z" × 65 + "-learning-paths.conf"`), checked to sort after every override of
   every moved unit, then the effective working directory, `ExecStart` and environment of
   every unit are verified, API health, and the Studio, learning path and template
   endpoints (anonymous 401/403; public `/learning-paths` 200).
8. **Frontend**: the restarted worker builds and prerenders with the new code against the
   production API → `releases/<release>` → `normalise_release_permissions()` → atomic
   `current`.
9. **Verify**: 755/644; the release contains the Studio and learning paths and a prerendered
   `/learning-paths`; the home page serves the new release; `/`, `/articles`, `/quotes`,
   `/courses`, `/shop`, `/sitemap.xml`, `/robots.txt`, `/learning-paths`, `/api/v1/health`
   answer 200; protected files and `.env` files are unreadable; anonymous admin and account
   endpoints answer 401/403.

**Automatic restore**: from the switch on, any failed check or unexpected error removes
the Phase 2 override, restarts the units (they run `dfd52b8` again through the Phase 1
override, with their original environment files) and points `current` back at the
previous release. **The database is never downgraded or restored automatically**; the old
code ignores the new tables, so no production data is lost.

## After deploying: CMS checks

1. **Learning › Learning paths** → New learning path → add two published programmes, mark
   one optional, add a stage, save, Preview, Publish. Open `/learning-paths/<slug>`.
2. As a signed-in test learner: Start the path; progress follows the programmes' own
   enrolments; a premium programme shows its purchase option and is not unlocked.
3. **Publishing Studio › Templates** → use *Listicle* with a title → a new draft opens;
   unfilled placeholders are listed and block publishing.
4. **Save as template** on an article or course → it appears under *My private templates*.
5. **Import learning path** with the example package (replace the course slugs) → preview →
   draft → **Import history › Undo**.
6. Existing content behaves as before: an article, a course page and lesson, a premium
   download, an old redirect, the sitemap.

## Rollback

Use the rollback block from the PR comment (`TARGET=production CONFIRM=yes`). It removes only
the Phase 2 override recorded in `production.state` (refusing if the Phase 1 override is
missing), restarts both services on `dfd52b8` (original environment files,
checksums compared with the backup), points `current` back at the previous release and
checks the public site serves it. It does not touch the database; the dump stays in the
backup folder for a deliberate, manual decision only.
