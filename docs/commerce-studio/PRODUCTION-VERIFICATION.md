# Production verification (read-only)

Script: `deploy/commerce-studio/verify-commerce-studio.sh` (in `SHA256SUMS`), run with the
copy-paste command provided with the approved merge commit. It changes nothing: SELECT-only
database access in a read-only transaction, no secret printed (only the Paystack key's
mode). It checks:

- backend release: record, checkout at the merged commit with no local changes, script
  checksums, the three services active from the new checkout, `/health` release, previous
  backend kept;
- frontend release: the publishing worker builds the **new** frontend (so CMS publications
  never bring back an old one), live release contents (Commerce Studio, Quotes Studio,
  quote collection layout), prerendered pages, permissions, previous release kept;
- database revision `b3f6d2a8c041`, database identity, staging on a different database;
- quote image worker heartbeat with the new release;
- public pages, shop, a product page and its API, cart and checkout pages, cart quote,
  catalogue, shop status;
- anonymous access refused on admin and account APIs (Commerce Studio included); download
  links need a valid token; private files and env files are not readable; product files
  are outside the public site;
- payment safety: Paystack key mode, `PAYMENTS_LIVE_ALLOWED`, checkout mode, payment
  currencies, USD confirmation, public checkout closed; test/live isolation (attempts and
  memberships never mix modes; test purchases only by test accounts);
- USD readiness: products, plans and paid courses without USD, items unavailable until
  priced, historical KES transactions (unchanged);
- SEO: sitemap and robots unchanged, titles and canonical links present, no rating claims.
