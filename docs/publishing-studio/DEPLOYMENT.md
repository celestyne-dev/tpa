# Publishing Studio — production deployment and rollback

**Nothing here has been run by Claude.** The owner approved deploying straight to
production (2026-12-25) after the staging run, which completed migration, backend switch,
API/Studio checks, compile, prerender and release, and was rolled back automatically only
because the staging site is behind HTTP Basic authentication. Staging (database at
`a4d7e2c9b630`, Basic auth, configuration) is left as it is.

| Script | Use |
| --- | --- |
| [`deploy/publishing-studio/production-deploy.sh`](../../deploy/publishing-studio/production-deploy.sh) | The production deployment (one command; SHA-pinned block in the final PR #24 comment) |
| [`deploy/publishing-studio/rollback-publishing-studio.sh`](../../deploy/publishing-studio/rollback-publishing-studio.sh) | Code + frontend rollback (`TARGET=production`); never touches the database |
| `deploy/publishing-studio/staging-deploy.sh` | Historical (the staging run). Do not run again. |

The command block fetches `main` into the existing production checkout (as its owner, or
with a per-command `safe.directory`), extracts the script **from the approved commit**,
verifies its SHA-256 and runs it with `APPROVED_SHA=<merged commit> CONFIRM=yes`.

## What changes

| | |
| --- | --- |
| Code | Studio branch on top of `main` (`d78fe78`, the PR #23 merge commit). Production today: `c4a4387` + the uncommitted `site_builder.py` fix (SHA-256 `7759c8d5…01ec`), whose committed form is `normalise_release_permissions()` |
| Database | One additive migration **`a4d7e2c9b630`** after `c3e9a5f17b42`: new tables `content_imports` and `product_samples`; new column `courses.format` (NOT NULL, default `course`). No existing row changes. Downgrade drops exactly these. |
| Python | PyYAML 6.0.5 (new), pypdf 7.2.0 (from Phase 0.1) — installed in a new virtualenv |
| Frontend | `npm ci` in the new checkout (axios 1.22.0, vite 8.3.8 from Phase 0.1) |
| Config | Optional: if the environment file sets `RESOURCE_FILE_FORMATS` explicitly, add `,mp3,m4a` to allow audio lessons. Large audio uploads also need nginx `client_max_body_size` ≥ `PRODUCT_FILE_MAX_MB`. |

## How the production script works

Verified facts are built in and checked (checkout `/var/www/tpa-production-seo-c4a4387` at
`c4a43874cb5d…`, database `tpa_production` at `c3e9a5f17b42`, `tpa-production-api.service`
on 8101 and `tpa-publish-worker.service` active as `tpa-staging`, live release under
`/var/www/tpa-production-site/releases/`, the `site_builder.py` fix hash); any mismatch stops
before anything changes.

1. **Commit**: `APPROVED_SHA` is a full SHA on `origin/main` containing the production commit,
   the migration, the Studio and `normalise_release_permissions()`. Git's ownership check is
   satisfied per command with `safe.directory` for that checkout only (nothing global).
2. **Environment and isolation**: effective systemd `EnvironmentFiles` (after all drop-ins and
   resets) of API and worker separately; effective values = systemd files → `backend/.env`
   (loaded by `wsgi.py`) → defaults. Database vs staging by PostgreSQL server identity + name;
   media, product-file, upload, release and `current` paths identical for API and worker and
   disjoint from staging; product files outside public dirs and nginx roots; the service user
   can write releases; ≥ 4 GB free. **Pre-check**: the live site must already pass every
   public check below (the staging lesson), before anything changes.
3. **Backups** in `/var/backups/tpa-studio-production-<time>/`: verified `pg_dump`, verified
   media and product-file archives, every environment file (with checksums), unit
   definitions, uncommitted diff, live release path.
4. **New checkout** `/var/www/tpa-production-studio-<sha7>`; old checkout and live release
   untouched. Untracked `backend/.env`, `backend/.worker.env`, other `.env` files and
   `frontend/.env*` copied with owner and mode (every variable and secret preserved). New
   virtualenv; owned by `tpa-staging:tpa-staging`; `npm ci` + compile as the service user;
   `backend/instance` writable.
5. **Per-unit environment**: the drop-in resets `EnvironmentFile=`, lists the unit's own files
   in the same order (API `.env`; worker `.env`, `.worker.env` — kept separate), then
   `.deploy-<unit>.env` holding only paths: new `FRONTEND_DIR`/manifest,
   `PUBLISH_API_URL=http://127.0.0.1:8101/api/v1`, and today's data paths.
6. **Migration** `a4d7e2c9b630` (additive), new code, as the service user.
7. **Switch**: drop-in `zzzz-90-publishing-studio.conf` sorts after every existing override
   (checked); effective working directory, `ExecStart` and environment of every unit are
   verified afterwards; then API health and the Studio endpoint.
8. **Frontend**: the restarted worker builds with the new code and production API →
   prerender → `releases/<release>` → `normalise_release_permissions()` → atomic `current`.
9. **Verify**: 755/644; release contains the Studio; home page serves the new release; `/`,
   `/articles`, `/quotes`, `/courses`, `/shop`, `/sitemap.xml`, `/robots.txt`,
   `/api/v1/health` = 200; `/redirects.json`, `/prerender-manifest.json`, `.env` files and
   `/.git/HEAD` unreadable; anonymous `/api/v1/admin/{articles,users,imports/kinds}` = 401/403.

**Automatic restore**: after the switch, any failed check or unexpected error removes the
drop-ins, restarts the units on the old checkout with their original environment files and
points `current` back at the previous release. **The database is never downgraded or
restored automatically** (additive migration; the old code works with it; no data loss).
Secrets are never printed; database settings reach libpq through environment variables.

## After deploying: CMS checks

1. Sign in; **Content › Publishing Studio** opens with your shortcuts.
2. Import the *Article (Markdown)* template → preview → save as draft → **Import history ›
   Undo** removes it.
3. Export an existing article (Markdown) and a course package; nothing changes on the site.
4. **Publishing calendar** and **Media tools** open (the media report changes nothing).
5. Public site: an article, a course page (format label), a product page, a premium download
   from an account and an old redirect behave as before.
6. Optional: on a draft course with a linked product, add an MP3 **Audio** block and play it
   as an enrolled test learner; add a free sample to a draft product.

## Rollback

Use the rollback block from the final PR #24 comment (`TARGET=production CONFIRM=yes`): it
removes the deployment drop-ins, restarts both services on the old checkout with the
original environment files (checksums compared with the backup), points `current` back at
the previous release and checks the public site serves it. It never touches the database;
the pre-deployment dump stays in the backup folder for a deliberate manual decision only.

Roll back if: API health fails, public pages, redirects or the sitemap regress, learners
can't open lessons, premium downloads fail, or a site build fails.
