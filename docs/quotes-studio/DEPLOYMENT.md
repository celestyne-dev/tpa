# Quotes Studio: production deployment and rollback

**Nothing here has been run on the VPS. Deploy only after the PR is merged and you have approved the release.**

## Baseline the scripts expect (checked before anything changes)

| | |
| --- | --- |
| Live checkout | `/var/www/tpa-production-paths-f239fc5` at `f239fc57d3cac91798e64521160380b626f88725` |
| Database | `tpa_production` at revision `c5e1f7a2b948` |
| Override in effect | the `DROPIN_NAME` recorded in `/etc/tpa-studio/production.state` (65 × `z` + `-learning-paths.conf`), confirmed in systemd as the last-sorting drop-in |
| Services | `tpa-production-api.service`, `tpa-publish-worker.service` (user `tpa-staging`, port 8101) |
| Site | `/var/www/tpa-production-site/current` → a release in `releases/` (today `20261225-170452-job219`; pin it with `EXPECTED_RELEASE=` if you want the script to stop when the site was rebuilt since) |
| New unit | `tpa-production-quote-images.service` must not exist, unless it is a stopped leftover written by this script |

The script stops, changing nothing, if any of these differ. It also stops if production and staging share a database, storage or release directory.

## What the deployment does

`deploy/quotes-studio/production-deploy.sh`

1. Verifies everything above and checks the live site before any change.
2. Clones the GitHub remote into `/var/www/tpa-production-quotes-<sha7>` and pins `APPROVED_SHA`. That commit must be on `origin/main`, contain f239fc5, contain the migration and the Quotes Studio files, and **its `deploy/quotes-studio/SHA256SUMS` must verify**. The script you run must be byte-identical to the one in that commit.
3. Takes backups: a database dump (checked readable), environment files with checksums, unit definitions, the media and product-file archives (checked), and the path of the live release.
4. Installs dependencies in a new virtualenv (Pillow must have WebP and FreeType) and compiles the frontend as the service user.
5. Checks, with the new code and as the service user, that media storage (public and private) is writable, so the image worker can save graphics. Then it runs the additive migration `c5e1f7a2b948 → d8f3a6b1c274`.
6. Adds **one** drop-in that sorts after every existing one (66 × `z` + `-quotes-studio.conf`). It points the units at the new checkout and keeps their environment files in the same order, followed by a new `.deploy-<unit>.env` holding the data paths, the prerender API and **`TPA_RELEASE=<sha12>`**.
7. Restarts the units and checks that:
   - `/api/v1/health` reports the new release (this fixes the outdated identifier);
   - the Quotes Studio admin endpoints exist and refuse anonymous visitors;
   - the public quote endpoints answer.

   Then it creates and starts the **background image worker**, `tpa-production-quote-images.service`:
   - It runs as the same user, with the publishing worker's environment files, from the new checkout.
   - It is limited to `CPUQuota=50%` and `MemoryMax=768M`, at `Nice=10` and idle I/O priority.
   - `ProtectSystem=strict` leaves only `MEDIA_ROOT` and the instance folder writable.

   The script then waits for the worker's heartbeat and checks that the heartbeat carries the new release id. See [WORKER.md](WORKER.md).
8. Queues a site build with the new code against the production API, waits for it, and checks that `current` moved to a new release with 755/644 permissions. The release must contain the Quotes Studio bundle and the prerendered `/quotes`, `/affirmations` and `/learning-paths`.
9. Checks the public site: routes return 200, protected files can't be read, and admin and account endpoints return 401/403 to anonymous visitors.

**Any failure after step 6 restores everything automatically:**

- The image worker unit is stopped, disabled and removed.
- The new drop-in is removed and the units restart on f239fc5.
- `current` is pointed back at the previous release.
- The deployment record is put back.

The database is never downgraded or restored by either script.

## Commands (on the VPS, as root)

```bash
SHA=<merge commit of the PR>
cd /root
git -c safe.directory='*' clone --quiet https://github.com/celestyne-dev/tpa.git tpa-quotes-review
cd tpa-quotes-review && git -c advice.detachedHead=false checkout --quiet "$SHA"
(cd deploy/quotes-studio && sha256sum -c SHA256SUMS)        # both files: OK
# Optional: stop if the site was rebuilt since you checked the live release.
APPROVED_SHA="$SHA" EXPECTED_RELEASE=/var/www/tpa-production-site/releases/20261225-170452-job219 \
  bash deploy/quotes-studio/production-deploy.sh   # asks for YES
```

The clone uses a scoped `-c safe.directory` setting and changes no global Git configuration. Use the production checkout's own origin URL if it differs from the one above.

### Rollback (code and frontend release only)

```bash
TARGET=production bash /root/tpa-quotes-review/deploy/quotes-studio/rollback-quotes-studio.sh
```

The rollback:

- Stops, disables and removes `tpa-production-quote-images.service`. It refuses if a unit of that name was not written by the deployment script. Queued image jobs stay in the database and resume after a future deployment.
- Removes only the Quotes Studio drop-in, so the Phase 2 override and f239fc5 are in effect again.
- Restarts the units and checks `/health`.
- Points `current` at the previous release.
- Restores the deployment record. The rolled-back record is kept beside it.

The database stays at `d8f3a6b1c274`; f239fc5 works with it. The backup folder printed by the deployment holds the pre-deployment dump if a restore is ever needed, but that is a separate, manual decision.

## Sandbox rehearsal (2026-12-26, final scripts)

The scripts were run end to end in a sandbox copy of the VPS layout:
- fake `systemctl`, which tracks the drop-ins and creates, starts and removes the new unit;
- fake `psql`, `curl` and `flask`, each with failure switches;
- a real Git remote and real ownership checks.

Every run started from the Phase 2 production state (record, overrides, release).

| Scenario | Result |
| --- | --- |
| Successful deployment | SUCCESS: override sorts after `…-learning-paths.conf`; `TPA_RELEASE` verified through `/health`; SHA256SUMS verified; image worker unit created, started, heartbeat with the new release seen. `systemd-analyze verify` reports nothing for the generated unit. |
| Rollback after success | image worker stopped and removed; units back on the Phase 2 checkout; previous release current; deployment record identical to Phase 2 |
| Media storage not writable | **stopped before the switch** ("nothing was switched"): no unit, no drop-in, database untouched |
| Image worker fails to start | rolled back automatically: unit removed, Phase 2 override effective, previous release current, record restored |
| Image worker crashes right after starting | rolled back automatically (same checks) |
| Image worker never reports a heartbeat | rolled back automatically |
| Heartbeat from a stale release | rolled back automatically (the heartbeat must carry the new release id) |
| `/health` reports the old release | rolled back automatically |
| Site build fails | rolled back automatically, including `current` |
| A unit with the same name exists that the script didn't write | deployment stops before any change; rollback refuses to remove it |
| `EXPECTED_RELEASE` doesn't match the live release | deployment stops before any change |
| `shellcheck -S warning` on both scripts | clean |

The rehearsal disabled only the root check, and the check that the running script equals the committed one, because the sandbox runs a path-rewritten copy.

## Smoke test after deployment

- [ ] `curl -s https://thinkpositivealways.com/api/v1/health` shows `"release": "<sha12>"`.
- [ ] `/quotes` shows the hub. Sections with no published content stay hidden.
- [ ] `/affirmations` loads. Topic and emotion pages appear once quotes are published.
- [ ] Admin › Quotes Studio opens with 0 quotes. *Categories & themes* lists 35 categories, 20 emotional themes and 15 affirmation categories.
- [ ] Existing quote collections at `/quotes/<slug>` look as before, with the table of contents and "Share this collection".
- [ ] Create a draft TPA quote, approve and publish it. Check that its `/quotes/q/<slug>` page has `noindex`.
- [ ] `systemctl status tpa-production-quote-images` is active. **Image jobs** says the background worker is running.
- [ ] Image Studio preview renders. A small job for an approved TPA quote completes **after you close the page**, and its ZIP downloads.
- [ ] As a content editor, edit a published quote: the site still shows the approved text until an approver applies the proposal.
- [ ] Daily content shows the calendar in Africa/Nairobi time.
- [ ] Unchanged: AdSense, consent, payments (Paystack test mode), memberships and newsletters.
- [ ] Unchanged: staging, Women Shaping Futures and Reflect on God's Word sites.
