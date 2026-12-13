# SEO improvements: release checklist and handover

Covers PR #18 (Phase 1, `5e19386`) and PR #19 (part 2, branch `claude/tpa-seo-complete`).
Nothing here has been deployed. Run every server step on **staging first**.

## 1. What needs no server or CMS access (done in the repository)

- **Newsletter:**
  - `/newsletter/` is no longer blocked in robots.txt, so crawlers see its 301 to `/newsletter`.
  - Confirm, preferences and unsubscribe stay `noindex`; their token is only in the `#fragment`.
- **`/free-resources`:** published free titles and their links are in the prerendered HTML, with accurate meta descriptions.
- **Titles:** the brand is never repeated, and exact CMS SEO titles are untouched.
- **Courses listing:** with no published course, `/courses` is out of the sitemap and `noindex`. Both return automatically.
- **Redirects:** CMS redirects keep query strings, for site-internal destinations only.
- **Nginx example:** www answers with a 301 to the main address, and the redirect fallback receives the query string.
- **404 page:** no canonical or `og:url`.
- **Build checks:**
  - sitemap URLs are unique, on the site's own address, prerendered, indexable and self-canonical
  - `lastmod` values are valid dates
  - builds with indexing off render key pages `noindex`
- **Security:** `react-router` 8.5.2 (GHSA-2rq8-3rm6-2w8f, GHSA-qhgm-jj2j-75wj).

## 2. Release steps (staging first; production only after staging is approved)

Approved commit: the head of PR #19 once its checks pass (see the PR). Record the
current commit and release before starting (Stage A script: `tpa-stage-a-inspect.sh`).

1. **Code:** `git fetch origin <sha> && git checkout --detach <sha>` in the tier's checkout, then check `git rev-parse HEAD`.
2. **Dependencies:** `npm ci` in `<checkout>/frontend`, as the publishing worker's user. The worker runs only `npm run build`.
3. **Migrations:** none (no new Alembic revision).
4. **API:** reload it so the redirect change is used, with `sudo systemctl reload <tier>-api`. The publishing worker is not restarted for frontend-only changes; it rebuilds from the checkout.
5. **Nginx:** copy two changes from `deploy/nginx/tpa.conf.example` into the tier's site file:
   - `proxy_pass http://tpa_api/_redirect$uri$is_args$args;` in `@tpa_fallback`, keeping the tier's own upstream name and port
   - the `server_name www.<domain>` block returning `301 https://<domain>$request_uri`, with the main HTTPS block listing only `<domain>`

   Check the certificate covers www (`sudo certbot certificates`), run `sudo nginx -t`, then `sudo systemctl reload nginx`.
6. **Publish:** run `flask --app wsgi publish request --reason seo-release` in `<checkout>/backend` with the tier's `.env` loaded. Wait for `flask --app wsgi publish status` to show the job `succeeded` with a new release, and check that `readlink -f <site>/current` changed.
7. **Staging indexing:** `VITE_ALLOW_INDEXING` must be unset or `false` on staging. robots.txt must be `User-agent: *` / `Disallow: /`, and pages must be `noindex`.

## 3. Post-deployment checks (read-only; replace HOST)

```bash
H=https://HOST
curl -s -o /dev/null -w '%{http_code}\n' $H/                       # 200
curl -s $H/robots.txt                                               # staging: Disallow: /
curl -sI $H/newsletter/ | grep -iE '^(HTTP|location)'               # 301 -> /newsletter
for p in confirm preferences unsubscribe; do
  curl -s $H/newsletter/$p | grep -o '<meta[^>]*name="robots"[^>]*>'   # noindex
done
curl -s $H/free-resources | grep -o 'href="/shop/[^"]*"' | sort -u   # the free titles
curl -s $H/free-resources | grep -c 'is preparing'                  # 0
curl -s $H/newsletter | grep -o '<title>[^<]*</title>'              # brand once
curl -s $H/courses | grep -o '<meta[^>]*name="robots"[^>]*>'        # noindex while no course
curl -s $H/sitemap.xml | grep -c '<loc>'                            # URL count
curl -sI "$H/no-such-page?x=1" | head -1                            # 404
curl -sI "https://www.HOST/about?u=1" | grep -iE '^(HTTP|location)' # 301 -> https://HOST/about?u=1
```

For a CMS redirect, check the query is kept:
`curl -sI "$H/<old-path>?utm_source=t" | grep -i location`.

## 4. Rollback prerequisites

- **Before deploying, record:**
  - the previous commit (`git rev-parse HEAD`)
  - the live release (`readlink -f <site>/current`)
  - a copy of the nginx site file (`sudo cp <file> <file>.bak-seo`)
- **Site content:**
  - Point `current` back: `sudo -u <worker user> ln -sfn <previous release> <site>/current`.
  - Old releases beyond `PUBLISH_KEEP_RELEASES` are pruned by the worker. Copy the previous one aside first if you want to keep it regardless.
- **Code:** `git checkout --detach <previous commit>`, `npm ci` and reload the API.
- **Nginx:** restore the `.bak-seo` file, then `nginx -t` and reload.

## 5. CMS edits (staging first, then production; editor's task)

| Where | What | Exact change |
|---|---|---|
| Admin › Products › The 30-Day Mindset Reset Workbook | Description | Delete the paragraph "This title is in development and is not yet available to purchase. Details may change as it is finalised." |
| Admin › Products › The Daily Reflection Journal | Description | Delete the same paragraph |
| Admin › Products › The Confidence & Self-Worth Workbook | Description | Delete the same paragraph |
| Settings › Website sections › Show courses on the website | Courses links in menus | Only once a course is published. While off, menus drop every `/courses` link by design. |
| Admin › Navigation › Footer | Courses link | Optional, after courses are switched on |
| Admin › Pages, for `/cookie-policy`, `/accessibility`, `/advertising-policy`, `/community-guidelines`, `/copyright-policy`, `/disclaimer`, `/editorial-policy`, `/refund-policy` | Publication | These pages currently show the built-in **draft**, which is `noindex`. Publish the reviewed text as a CMS page at exactly that path, or mark it reviewed. They then become indexable. Legal review comes first. |
| Quote collections | Indexing | Unchanged: `noindex` until you approve specific collections |

The paragraph came from the starter catalogue, which seeded these titles as paid and
"coming soon". It is stored product content, so no code change removes it from existing
records. Do this only where the title is actually downloadable: its file is uploaded and
scanned, and "Get it free" delivers it.

Read-only check of course publication, on the VPS:

```sql
SELECT slug, title, status, noindex FROM courses ORDER BY status, slug;
```

## 6. Legacy redirects (audit done 13 December 2026; nothing approved or imported)

Files are in [`docs/seo/legacy-audit-2026-12/`](seo/legacy-audit-2026-12/README.md). The findings are in its `reports/tpa-legacy-audit-summary.md`.

**Audit result (840 URLs, 840 unique):**

| Decision | URLs | Rules |
|---|---:|---:|
| KEEP | 294 | none |
| 301 REDIRECT CANDIDATE | 79 | 61 |
| 404 (correct as is) | 101 | none |
| 410 CANDIDATE | 186 | 171 |
| INDEXING REVIEW | 19 | none (CMS or Search Console) |
| MANUAL REVIEW | 159 | editor decides |
| FETCH ERROR (`http://` homepage variants, not checked) | 2 | none |

Every 301 target is a page confirmed live on 13 December 2026. None points at the homepage, and none is a loop or a chain. Visitors' query strings are kept (PR #19).

**Approval workflow (editor):**

1. In `import/proposed-decisions.csv`, set `approved=yes` and `approved_by=<name>` on each accepted row. Correct `decision` or `target` where needed, and decide the manual-review rows. Never approve in bulk without reading the target.
2. Re-run the cleanup command from the folder's README with `--gate --out migration/cleanup`. It must report 0 errors. "Ready for staging" stays "no" until every URL has a decision. That is acceptable for a partial import, but say so in the release notes.
3. **Staging import:**
   - `flask --app wsgi legacy import-redirects migration/cleanup/approved-redirects.csv` (dry run; read the output). With `--apply` add `--actor-email <admin>` for the audit log.
   - then the same command with `--apply`
4. **410 rules:**
   - copy `migration/cleanup/tpa-legacy-gone.conf` to the staging Nginx include path
   - run `sudo nginx -t`, then reload
   - nothing goes into the production config at this stage
5. **Verify on staging:** run `python -m legacy_migration verify-status migration/cleanup/cleanup-decisions.csv --base https://<staging host> --expect --out migration/verify-staging.csv`. Every approved 301 should be one hop to a 200, every 410 should return 410, and every KEEP URL should still return 200.
6. **Rollback:**
   - Redirects are CMS records; delete them in Admin › Redirects, or re-import the previous CSV.
   - For the 410s, remove the include, run `nginx -t` and reload.
   - Before step 3, take a database backup (see `docs/backups.md`).
7. **Production promotion:** only after staging is verified and the editor signs off. Repeat steps 3 to 5 against production with the same approved files.

**Before staging (needs server or CMS access):**

- **Trailing-slash URLs.** Production returns 200 for slash URLs, with a canonical to the slashless URL. The repository's Nginx example sends a 301 instead. Compare the live Nginx config with the repository before deploying. Either behaviour is acceptable to Google, but the deployment should not change it by accident.
- **`http://` URLs.** Confirm that `http://thinkpositivealways.com/` and `http://www.thinkpositivealways.com/` each 301 in one hop to `https://thinkpositivealways.com/`.
- **`/article/<id>` URLs.** Seven URLs (`/article/36`, `/article/86`–`/article/96`) can only be mapped from the legacy CMS export.
- **404 canonical.** The live 404 page declares `canonical …/404`. PR #19 removes it; confirm after deployment.

## 7. Search Console follow-up (after the production release)

- **URL Inspection** ("Test live URL", then "Request indexing" where appropriate) for:
  - `/newsletter`
  - `/newsletter/` (expect "Page with redirect")
  - `/free-resources`
  - the five free product pages
  - `/about`
  - key articles
- **Indexing review from the legacy audit:** after release, request indexing for:
  - `/about`
  - `/shop`
  - `/free-resources`
  - `/courses` (only once courses are public)
  - `/partner-with-us`
  - `/affiliate-disclosure`
  - the four free product pages
  - the eight policy pages, once published
- **Legacy URLs:**
  - Use "Validate fix" on "Not found (404)" and "Soft 404" after approved redirects and 410s are live.
  - In "Excluded by 'noindex' tag", the 140 login, registration and search URLs and `/quotes` are expected.
- **Sitemaps:** resubmit `https://thinkpositivealways.com/sitemap.xml`.
- **Pages report:** watch "Blocked by robots.txt" for `/newsletter/` clear, and the 404 list shrink as redirects are approved. Expect weeks, not days. Indexing is Google's decision.
