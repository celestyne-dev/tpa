# Rollback

`TARGET=production bash /var/www/tpa-production-commerce-<sha7>/deploy/commerce-studio/rollback-commerce-studio.sh`

It removes only this release's overrides, so the API, worker and image worker run `b2d01ac`
again and the worker builds the `6f174fd` frontend through the untouched frontend-only
override; it points the site back at the previous release, checks the API and the site, and
restores the deployment record. The database is not changed: the old code ignores the promotion
tables and columns. Orders placed meanwhile keep their amounts. Settings saved meanwhile (e.g.
primary currency) stay stored but the old code ignores them.
