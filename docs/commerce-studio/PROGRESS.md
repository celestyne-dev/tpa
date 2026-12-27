# Progress

| Phase                             | Status                                                                                    |
| --------------------------------- | ----------------------------------------------------------------------------------------- |
| 0 Audit                           | Done (AUDIT.md)                                                                           |
| 1 USD-first + KES migration       | Done                                                                                      |
| 2–5 Shop, product, cart, checkout | Prices in `$`, discounts, honest currency states, phone fix; existing pages kept          |
| 6 Promotions                      | Done (codes, automatic, limits, scopes, reports)                                          |
| 7 Post-purchase                   | Existing (verified receipts, library, orders, guest recovery); discount shown in receipts |
| 8 Commerce Studio                 | Done (hub + promotions + currency + USD confirmation)                                     |
| 9 Imports                         | USD price shorthand; existing package import kept                                         |
| 10 Memberships                    | Currencies follow the shop; test-mode billing safeguard kept                              |
| 11 Emails                         | Discount line in receipts and confirmations                                               |
| 12 Reports                        | Discounts per currency; live/test and currencies never mixed                              |
| 13 Security                       | Reviewed (SECURITY.md)                                                                    |
| 14 i18n/a11y/SEO                  | Currency names for screen readers; offers follow payable prices; URLs unchanged           |
| 15 Tests                          | See TEST-RESULTS.md                                                                       |
| 16 Deployment                     | Script, rollback, verification; rehearsed                                                 |
| 17 Docs                           | This folder                                                                               |

**Pre-merge completion (2026-12-27):** see [REQUIREMENTS-MATRIX.md](REQUIREMENTS-MATRIX.md)
for every requirement with its status (implemented, reused and verified, partial, deferred,
merchant-blocked). Added in this round: shop shelves, type and price filters and pagination;
product outcomes, contents, related reading, uncropped gallery, delivery and refund notes;
cart covers; bundle import/export and published-items rule; checkout funnel; USD readiness
report; branded HTML emails; reconciliation test/live guard and timer installer; Paystack
readiness document.

## Deferred (with reasons)

- **Bundle-specific and membership discounts:** bundle discounts work through product scope;
  subscription discounts need provider plan changes.
- **Abandoned-checkout emails:** need marketing consent rules; not sent.
- **Wishlist, 3D mockups:** not justified by the current catalogue. The gallery shows every
  image whole and links to the full-size original instead of zooming.
- **Second payment provider:** needs a business decision and merchant approval.
- **Editing email templates in the CMS:** emails now have a branded HTML version generated
  from the reviewed plain text; editing wording in the CMS needs its own safety review.
- **Cart activity analytics:** carts live in the browser and are not tracked (privacy).
- **Category landing pages and related-courses lists:** categories are filtered shop views;
  course products link to their course.
- **Country, fees and churn analytics:** country isn't collected; Paystack fees aren't stored.

## Live-payment activation checklist

1. Paystack: business activated; international payments enabled; USD settlement account
   approved; live webhook URL saved.
2. Commerce Studio › Currency: the USD readiness report says "ready" (every published
   product, plan and paid course has a USD price). See PAYSTACK-READINESS.md.
3. Payment settings (Super Admin): tick the USD confirmation; enable USD; set a terms version.
4. Test mode: one complete USD test purchase with a test card (payment, webhook, download,
   receipt, refund) and one with a discount code.
5. Policies reviewed (terms, refunds, privacy) by the business; tax/invoicing reviewed by a
   professional.
6. Deployment: `PAYMENTS_LIVE_ALLOWED=true`, live secret key, SMTP mail.
7. Tick the live attestations; switch to Live; make one small real purchase, verify and refund
   it; confirm it appears under **live** in Reports.
