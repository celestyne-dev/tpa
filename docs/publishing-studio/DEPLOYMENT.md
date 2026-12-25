# Publishing Studio — staging and production deployment plan

**Nothing in this document has been run.** These are the commands for the owner to run on
the Hostinger VPS, staging first. Claude did not deploy, restart services or touch either
database.

## What is being deployed

| | Commit | Notes |
| --- | --- | --- |
| Production today | `c4a43874cb5d` | `/var/www/tpa-production-seo-c4a4387` + one uncommitted fix in `backend/app/services/site_builder.py` (SHA-256 `7759c8d5…01ec`) |
| Consolidated baseline (PR #23) | `115fdcaab189` | production line + #21 (committed permission fix) + Phase 0.1 security |
| Publishing Studio | branch `claude/tpa-publishing-studio` (see PROGRESS.md for the head SHA) | built on `115fdca` |

Database: production and staging are at `c3e9a5f17b42`. This release adds one migration,
**`a4d7e2c9b630`** (additive: table `content_imports`; column `courses.format` NOT NULL,
server default `course`). No existing row changes.

New Python packages: **PyYAML 6.0.5** (new), **pypdf 7.2.0** (from 6.21.4, Phase 0.1).
Frontend packages: axios 1.22.0, vite 8.3.8 (Phase 0.1) — `npm ci` is required because the
publish worker builds the site from the deployed `frontend/`.

## 0. Before you start

- PR #23 merged into `main` with a **merge commit** (not squash), then the Studio PR.
  Deploy the exact commit you tested (`git rev-parse HEAD` in the new directory).
- Do not assume `/var/www/tpa` is live. Read the real layout from systemd:

```bash
for s in tpa-staging-api tpa-production-api tpa-publish-worker; do
  echo "== $s"; systemctl cat $s.service | grep -E 'WorkingDirectory|EnvironmentFile|ExecStart|^Environment'
done
readlink -f /var/www/tpa-production-site/current
readlink -f /var/www/tpa-staging-site/current 2>/dev/null || ls -1t /var/www/tpa-staging-site/releases | head -3
```

Write down for each environment: code directory (`$OLD`), environment file (`$ENVFILE`),
virtualenv (`$VENV`), `MEDIA_ROOT`, `PRODUCT_FILES_ROOT`, `FRONTEND_DIR`, `DATABASE_URL`.

## 1. Backups (each environment, right before its switch)

```bash
STAMP=$(date +%Y%m%d-%H%M%S); B=/var/backups/tpa-studio-$STAMP; sudo mkdir -p $B
set -a; . "$ENVFILE"; set +a
pg_dump --format=custom --file=$B/db.dump "$DATABASE_URL"            # database
sudo tar -C "$(dirname "$MEDIA_ROOT")" -czf $B/media.tgz "$(basename "$MEDIA_ROOT")"       # public + private media
sudo tar -C "$(dirname "$PRODUCT_FILES_ROOT")" -czf $B/product-files.tgz "$(basename "$PRODUCT_FILES_ROOT")"
sudo cp "$ENVFILE" $B/env.backup
readlink -f /var/www/tpa-production-site/current > $B/current-release.txt   # or the staging path
# Production only: keep the server-only permission fix exactly as it is.
cd "$OLD" && git rev-parse HEAD > $B/old-commit.txt && git diff > $B/server-only.diff
sha256sum backend/app/services/site_builder.py | tee $B/site_builder.sha256   # expect 7759c8d5…01ec
pg_restore --list $B/db.dump | head -5     # proves the dump is readable
```

## 2. New code directory (never deploy over the old one)

The old directory stays untouched (it keeps the uncommitted fix) and is the rollback.

```bash
NEW=/var/www/tpa-production-studio-$(git -C "$OLD" rev-parse --short=7 <SHA>)   # staging: tpa-staging-studio-…
git -C "$OLD" fetch origin
git -C "$OLD" worktree add "$NEW" <SHA>          # detached at the tested commit
cd "$NEW" && git log -1 --format='%H %s'
sudo chown -R "$(stat -c %U "$OLD")":"$(stat -c %G "$OLD")" "$NEW"
```

The committed `normalise_release_permissions()` replaces the server-only hotfix (same
effect: directories 755, files 644 before going live; see Phase 0 report).

## 3. Dependencies and build

```bash
cd "$NEW/backend"
python3 -m venv .venv && .venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
.venv/bin/python -c "import yaml, pypdf; print(yaml.__version__, pypdf.__version__)"   # 6.0.5 7.2.0
cp -a "$OLD/backend/instance" "$NEW/backend/" 2>/dev/null || true   # only if instance/ holds runtime state
cd "$NEW/frontend" && npm ci && npm run build      # proves the build works before the switch
```

If `$ENVFILE` lives inside `$OLD` (e.g. `$OLD/backend/.env`), copy it to `$NEW/backend/.env`
and change only `FRONTEND_DIR=$NEW/frontend` (and any path that pointed into `$OLD`).

## 4. Database migration

```bash
cd "$NEW/backend" && set -a && . "$ENVFILE" && set +a
.venv/bin/flask --app wsgi db current       # expect c3e9a5f17b42 (head)
.venv/bin/flask --app wsgi db upgrade       # applies a4d7e2c9b630
.venv/bin/flask --app wsgi db current       # expect a4d7e2c9b630 (head)
psql "$DATABASE_URL" -c "SELECT format, count(*) FROM courses GROUP BY 1"   # all 'course'
```

## 5. Switch (staging first)

Point the service at `$NEW` with a systemd drop-in (keeps the original unit file):

```bash
sudo systemctl edit tpa-staging-api.service      # production: tpa-production-api and tpa-publish-worker
#   [Service]
#   WorkingDirectory=$NEW/backend
#   ExecStart=             (blank line clears the old one, then the same command with $NEW paths)
#   ExecStart=$NEW/backend/.venv/bin/gunicorn …same arguments…
#   EnvironmentFile=…      (only if it changed)
sudo systemctl daemon-reload && sudo systemctl restart tpa-staging-api
```

## 6. Staging smoke tests

```bash
curl -fsS http://127.0.0.1:8100/api/v1/health && echo
curl -fsSI https://<staging host>/ | head -1;  curl -fsSI https://<staging host>/sitemap.xml | head -1
curl -sI https://<staging host>/redirects.json | head -1           # 403/404
curl -sI https://<staging host>/prerender-manifest.json | head -1  # 403/404
```

In the staging CMS:

1. Sign in; **Content › Publishing Studio** shows the shortcuts for your role.
2. **Import article**: download *Article (Markdown)*, paste it, **Preview**, **Save as draft**;
   open the draft; **Undo** from Import history removes it.
3. **Import learning programme** with *programme-package.zip*: a draft masterclass with 2
   modules, 3 lessons, 2 assessments; no enrolment, not published; then Undo.
4. **Import digital product** with *product-package.zip*: draft, *coming soon*, one private
   PDF (check it is under `PRODUCT_FILES_ROOT`, not `MEDIA_ROOT/public`); then Undo.
5. Existing content: an existing article, course lesson (as a learner), product page, a
   premium download and a legacy redirect still work.
6. Publishing worker: request a build (**Publishing jobs › Publish now**), wait for
   *succeeded*, then check permissions of the new release:

```bash
R=$(readlink -f /var/www/tpa-staging-site/current)
find "$R" -type d ! -perm 755 | head; find "$R" -type f ! -perm 644 | head   # both empty
```

## 7. Production

Repeat sections 1–6 for production (`tpa-production-api`, `tpa-publish-worker`, port 8101,
`/var/www/tpa-production-site`). After the switch:

```bash
curl -fsS http://127.0.0.1:8101/api/v1/health && echo
systemctl is-active tpa-production-api tpa-publish-worker tpa-backup.timer tpa-analytics-maintain.timer
journalctl -u tpa-production-api -n 50 --no-pager
```

Do **not** run the import smoke tests against production content unless you want the
drafts; if you do, undo them.

## Rollback

Roll back if: health fails, any public page/redirect/sitemap regresses, learners can't open
lessons, downloads fail, the publish job fails or a release has wrong permissions.

1. Code: remove the drop-in (`sudo systemctl revert tpa-staging-api` / the production
   units), `daemon-reload`, restart. The old directory `$OLD` is unchanged.
2. Database (usually not needed: the old code ignores the new table and column). Only the
   new code has the migration, so run it **from the new directory**:
   `cd "$NEW/backend" && .venv/bin/flask --app wsgi db downgrade c3e9a5f17b42`
   (drops `content_imports` and `courses.format`; import history and non-"course" formats
   are lost, imported drafts remain), **or** restore the backup:
   `pg_restore --clean --dbname "$DATABASE_URL" $B/db.dump`.
3. Website: point `current` back to the release in `$B/current-release.txt`
   (`ln -sfn <release> /var/www/tpa-production-site/current.new && mv -T … current`), or
   request a build from the old code.
4. Files: restore `$B/media.tgz` / `$B/product-files.tgz` only if files were damaged.
