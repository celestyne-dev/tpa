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

## Deferred (with reasons)

- **Bundle-specific and membership discounts:** bundle discounts work through product scope;
  subscription discounts need provider plan changes.
- **Abandoned-checkout emails:** need marketing consent rules; not sent.
- **Wishlist, product gallery zoom, 3D mockups:** not justified by the current catalogue;
  existing cover/mockup images are used.
- **Second payment provider:** needs a business decision and merchant approval.
- **Editable HTML email templates:** emails stay plain text with a delivery log.
- **Country, fees and churn analytics:** country isn't collected; Paystack fees aren't stored.

## Live-payment activation checklist

1. Paystack: business activated; international payments enabled; USD settlement account
   approved; live webhook URL saved.
2. Commerce Studio › Currency: every product for sale has a USD price.
3. Payment settings (Super Admin): tick the USD confirmation; enable USD; set a terms version.
4. Test mode: one complete USD test purchase with a test card (payment, webhook, download,
   receipt, refund) and one with a discount code.
5. Policies reviewed (terms, refunds, privacy) by the business; tax/invoicing reviewed by a
   professional.
6. Deployment: `PAYMENTS_LIVE_ALLOWED=true`, live secret key, SMTP mail.
7. Tick the live attestations; switch to Live; make one small real purchase, verify and refund
   it; confirm it appears under **live** in Reports.
