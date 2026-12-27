# Deployment

Script: `deploy/commerce-studio/production-deploy.sh` (checksums in `SHA256SUMS`). Run as root
on the VPS through the copy-paste command provided with the approved merge commit; it clones
that commit from the production checkout's own origin, checks the tree and checksums, and asks
you to type YES.

What it does, in order:

1. Verifies production: the API, publishing worker and image worker run `b2d01ac` from
   `/var/www/tpa-production-quotes-b2d01ac` through the Quotes Studio override; the worker builds
   the `6f174fd` frontend through the frontend-only override; both records in
   `/etc/tpa-studio/`; database `tpa_production` at `d8f3a6b1c274`; staging isolated (database
   identity and storage paths); disk space; the live site answers.
2. Clones the approved commit into `/var/www/tpa-production-commerce-<sha7>`; checks it is on
   `main`, contains both production commits and has the expected files.
3. Reports how many products are priced only in KES and the current checkout mode.
4. Backs up the database (verified), environment files, unit definitions, media and product
   files.
5. Installs Python and Node dependencies and compiles the frontend as the service user.
6. Runs the additive migrations `a9e4c7b2d518` (promotions) and `b3f6d2a8c041` (three
   product list columns with an empty-list default: outcomes, contents, related articles).
7. Adds one override per service that sorts after all existing ones and resets the environment
   list (so the frontend-only override is superseded, not deleted); restarts the three services;
   checks `/health` reports the new release, new endpoints exist and the image worker's heartbeat
   carries the new release id.
8. Builds and prerenders the site with the new code; atomic release switch.
9. Verifies permissions, markers, prerendered pages, the SEO guard (head tags and JSON-LD
   identical except offers; sitemap and robots identical), public routes, protected files,
   anonymous admin/account refusals, and that the checkout mode did not change.

**Not done by the deployment:** the membership reconciliation timer. After the release is
verified, and only if you approve it, install it separately:
`CONFIRM=yes bash deploy/commerce-studio/install-membership-reconcile-timer.sh` (from the new
checkout; `--status` is read-only, `--remove` uninstalls). It runs hourly with whatever code and
environment the production API runs, refuses older releases, charges nothing and asks Paystack
only about memberships of the active key's mode.

Any failure after step 7 removes the new overrides, restarts the services and points the site
back at the previous release. The database is never downgraded. Payment settings are never
changed.
