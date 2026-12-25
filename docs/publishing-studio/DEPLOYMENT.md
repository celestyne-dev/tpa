# Publishing Studio — deployment (staging, then production) and rollback

**Nothing here has been run.** Claude did not deploy, migrate, restart services or touch
either database. The owner runs these on the VPS, staging first, and merges PR #24 only
after testing staging.

| Script (copy and paste as root) | What it does |
| --- | --- |
| [`deploy/publishing-studio/staging-deploy.sh`](../../deploy/publishing-studio/staging-deploy.sh) | Deploys `origin/claude/tpa-publishing-studio` to staging (`tpa-staging-api`, port 8100) |
| [`deploy/publishing-studio/production-deploy.sh`](../../deploy/publishing-studio/production-deploy.sh) | Deploys `origin/main` to production (`tpa-production-api`, `tpa-publish-worker`, port 8101) — only the tree that was tested on staging |
| [`deploy/publishing-studio/rollback-publishing-studio.sh`](../../deploy/publishing-studio/rollback-publishing-studio.sh) | Rolls either environment back (`TARGET=staging` or `TARGET=production`) |

### SHA-pinned staging commands (Hostinger VPS terminal)

Use the commit SHA and script checksums given in the latest PR #24 comment. The scripts are
taken from git at that exact commit (not from a branch that could move):

```bash
sudo -i
SHA=<commit SHA from the PR #24 comment>
REPO=$(git -C "$(systemctl show -p WorkingDirectory --value tpa-staging-api)" rev-parse --show-toplevel)
git -C "$REPO" fetch --quiet origin claude/tpa-publishing-studio
git -C "$REPO" merge-base --is-ancestor "$SHA" origin/claude/tpa-publishing-studio && echo "commit OK"
git -C "$REPO" show "$SHA:deploy/publishing-studio/staging-deploy.sh" > /root/tpa-staging-deploy-${SHA:0:7}.sh
git -C "$REPO" show "$SHA:deploy/publishing-studio/rollback-publishing-studio.sh" > /root/tpa-rollback-${SHA:0:7}.sh
sha256sum /root/tpa-staging-deploy-${SHA:0:7}.sh /root/tpa-rollback-${SHA:0:7}.sh   # compare with the PR comment
REF=$SHA EXPECTED_SHA=$SHA bash /root/tpa-staging-deploy-${SHA:0:7}.sh
```

If anything fails, the script reverts by itself. To roll back later:
`TARGET=staging bash /root/tpa-rollback-${SHA:0:7}.sh`.

Production (only after staging approval and the PR #24 merge) uses the same pattern with
`production-deploy.sh` and `REF=origin/main`; it refuses any tree other than the one
recorded for staging.

## What changes

| | |
| --- | --- |
| Code | Studio branch on top of `main` (`d78fe78`, the PR #23 merge commit). Production today: `c4a4387` + the uncommitted `site_builder.py` fix (SHA-256 `7759c8d5…01ec`), whose committed form is `normalise_release_permissions()` |
| Database | One additive migration **`a4d7e2c9b630`** after `c3e9a5f17b42`: new tables `content_imports` and `product_samples`; new column `courses.format` (NOT NULL, default `course`). No existing row changes. Downgrade drops exactly these. |
| Python | PyYAML 6.0.5 (new), pypdf 7.2.0 (from Phase 0.1) — installed in a new virtualenv |
| Frontend | `npm ci` in the new checkout (axios 1.22.0, vite 8.3.8 from Phase 0.1) |
| Config | Optional: if the environment file sets `RESOURCE_FILE_FORMATS` explicitly, add `,mp3,m4a` to allow audio lessons. Large audio uploads also need nginx `client_max_body_size` ≥ `PRODUCT_FILE_MAX_MB`. |

## How the scripts work

Order: checks → backups → new checkout → migrate → switch backend → health → build and
prerender with the new code against this environment's new API → atomic frontend release
→ public verification. The old backend never has to render the new frontend, and the new
frontend is never prerendered against the old schema or the other environment.

1. **Discover and prove isolation.** Checkout, environment file, virtualenv, service users
   and every `tpa-*` unit running from the checkout (API, publish worker, timer services)
   are read from systemd; the API must bind its own port (8100 staging, 8101 production).
   Isolation is proven, not assumed: databases are compared by **server identity** (the
   PostgreSQL instance's start time and port, plus the database name, so `localhost`,
   `127.0.0.1` and a socket all resolve the same), and the effective media, product-file,
   upload, release and `current` paths of both environments must not overlap. `current`
   must be `<site>/current` pointing into `<site>/releases`; product files must not sit under
   a public directory or any nginx `root`; the build user must be able to write releases.
2. **Back up** database (`pg_dump`, verified), environment file (+ checksum), old commit,
   uncommitted diff, `site_builder.py` hash, media and product-file archives, unit files and
   the live release path.
3. **New checkout** `/var/www/tpa-<env>-studio-<sha7>`; the old directory (with production's
   server-only fix) is untouched. Untracked frontend setting files (`frontend/.env*`, e.g.
   `VITE_SITE_URL`, indexing) are carried over so each environment keeps its own public
   settings. New virtualenv; `npm ci` and a compile check (client + SSR, no prerender).
4. **New environment file** `/etc/tpa-studio/<env>-<sha7>.env` (600): the live one with
   `FRONTEND_DIR` → new checkout, data paths pinned to where they are today, and
   **`PUBLISH_API_URL` set explicitly**: staging `http://127.0.0.1:8100/api/v1`, production
   `http://127.0.0.1:8101/api/v1` (the build passes it to the prerenderer as
   `PRERENDER_API_URL`).
5. **Migrate** (additive; the old code keeps working on the new schema).
6. **Switch the backend** with systemd drop-ins (working directory, environment file,
   `ExecStart`; `User=` and permissions unchanged), then require API health and the Studio
   endpoint (401/403 when signed out).
7. **Release the frontend** through the existing publishing pipeline: a build job runs as
   the worker's user with the new code — build, prerender against the new API, copy to
   `<site>/releases/<release>`, `normalise_release_permissions()` (755/644), atomic rename of
   `current`.
8. **Verify** release permissions; the release contains the Studio; the public home page
   references the new release's script (proves nginx serves it); `/`, `/articles`,
   `/courses`, `/shop`, `/sitemap.xml`, `/robots.txt`, `/api/v1/health` answer 200;
   `/redirects.json`, `/prerender-manifest.json`, `/.env`, `/backend/.env`, `/frontend/.env`,
   `/.git/HEAD` are not readable; the Studio API refuses anonymous visitors.
   **Any failure after the switch reverts automatically**: drop-ins removed, units
   restarted on the old code, `current` pointed back at the previous release.

Secrets are never printed: database credentials reach `psql`/`pg_dump` through libpq
environment variables, not command lines or output.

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
bash /root/tpa-rollback-<sha7>.sh     # or paste deploy/publishing-studio/rollback-publishing-studio.sh
```

It removes the drop-ins and restarts the units on the old checkout, so the **previous
backend configuration** (unit files and the original environment file, verified against
its backup checksum) is in force again; points `<site>/current` back at the **previous
release** recorded before deploying (atomic rename) and checks the public site serves it;
then asks whether to downgrade the database to `c3e9a5f17b42` (drops `content_imports`,
`product_samples`, `courses.format`) or restore the pre-deployment dump. The old code works
with the migrated schema, so the database step is optional. Media and product files are
never moved.

Roll back if: API health fails, public pages, redirects or the sitemap regress, learners
can't open lessons, premium downloads fail, a site build fails, or a release has wrong
permissions.
