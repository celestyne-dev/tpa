# Test results

## Pre-merge completion round (2026-12-27, head aa0a0ad and later)

| Check                                       | Result                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| ------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Backend, SQLite, full suite (local)         | All passed, including new: editorial fields, readiness report, unpriced rows, funnel (and its permission), HTML emails, cart covers, draft items block bundle sales (`test_commerce_studio_completion.py`); bundle course + download fulfilment and refund (`test_courses_learning.py`); bundle import/export/undo/permission and new template fields (`test_imports_products.py`); membership shelf flag; reconciliation test/live guard; migration `b3f6d2a8c041` upgrade/downgrade |
| Backend lint/format                         | `ruff check .`, `ruff format --check .` clean                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| Frontend (vitest)                           | 841 passed (new: shelves, type/price filters, pagination, product sections, gallery orientation, editor fields, funnel, readiness)                                                                                                                                                                                                                                                                                                                                                    |
| Frontend lint/format                        | 0 errors (12 existing fast-refresh warnings); Prettier clean                                                                                                                                                                                                                                                                                                                                                                                                                          |
| Build + prerender (local)                   | 323 pages + 404                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| CI on the PR                                | See the PR checks: CodeQL, SQLite, PostgreSQL 16, frontend, build + prerender; dependency check reports only Pillow CVE-2026-137940 (no fixed release; `ImageMath` unused), not suppressed; npm audit 0; gitleaks no leaks                                                                                                                                                                                                                                                            |
| Deployment rehearsal (sandbox, real commit) | Success (migration d8f3a6b1c274 → b3f6d2a8c041), rollback (code and release restored, database kept), failed migration stops before the switch, SEO change rolled back automatically                                                                                                                                                                                                                                                                                                  |
| Timer installer rehearsal (sandbox)         | Install, first run, idempotent reinstall, refuses an older release, refuses foreign unit files, removal                                                                                                                                                                                                                                                                                                                                                                               |

All payment behaviour is still tested with the simulated Paystack only. Screenshots: 15
views at 320–1920px (fictional data, throwaway database, one simulated test-mode order); no
page overflow at any width. Fixed during review: gallery thumbnails cut portrait images;
Commerce Studio tabs hid "Payments" on wide screens.

## Automated (local, before the pull request)

| Suite                   | Result                                                                                                                                                                               |
| ----------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Backend (SQLite, full)  | All passed, including new `test_usd_first_commerce.py` (7), `test_promotions.py` (9), the USD import shorthand and the `a9e4c7b2d518` migration test (upgrade, data kept, downgrade) |
| Model ↔ migration drift | None                                                                                                                                                                                 |
| Backend lint/format     | `ruff check .`, `ruff format --check .` clean                                                                                                                                        |
| Frontend (vitest)       | 837 passed (new: dollar formatting, discount rows, discount code field, Commerce Studio, promotions, currency migration, USD confirmation)                                           |
| Frontend lint/format    | 0 errors; Prettier clean                                                                                                                                                             |

PostgreSQL, build + prerender, CodeQL and dependency checks run in CI on the pull request.

## Simulated vs real provider tests

All payment tests use the in-process fake Paystack API (the real provider code, network
replaced). No real Paystack request was made; a real test-mode USD purchase is on the live
checklist.

Covered: guest and account purchases, discount codes (valid, invalid, expired, future,
paused), global and per-customer limits, first purchase only, minimum subtotal, fixed-currency
mismatch, provider minimum, product scope, best automatic discount, tampered totals, release on
cancel and on expiry, redemption on verified payment, receipt and email discount lines,
promotion reports live/test, USD shown but not charged until confirmed, confirmation withdrawn,
KES only when chosen, currency migration (preview, stale preview, confirmation, deactivation,
permissions, history kept), existing KES-policy tests unchanged.

## Responsive checks (fictional data)

Cart and checkout (with a discount applied) at 320, 360, 375, 390, 414, 430, 768, 820, 1024,
1280, 1440, 1920, landscape 844×390 and 200% zoom (720×450 at 2×): no horizontal overflow; search,
log in and menu (or the full menu) on screen. Shop and product pages at 390 and 1440. Commerce
Studio, Promotions, Currency and Payment settings at 1440, 390 and 320. Found and fixed: checkout
cards 18px off-screen at 320–390px; currency table forcing page width on phones.

## Deployment rehearsal (sandbox, real commits)

Success; rollback (services back on `b2d01ac`, worker back on the `6f174fd` frontend, previous
release, record restored); SEO change, failed build and stale image-worker heartbeat each
restored automatically; failed migration stops before the switch. Found and fixed: the
drop-in listing bug (see AUDIT.md).
