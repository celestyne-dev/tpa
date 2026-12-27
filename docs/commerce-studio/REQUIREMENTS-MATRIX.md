# Requirements matrix (pre-merge review, 2026-12-27)

Status key: **Implemented** = new in PR #29 · **Reused** = already existed, checked and tested
in this review · **Partial** = works, with a stated gap · **Missing** · **Deferred** = left
out on purpose, with the reason · **Merchant** = blocked by an action only the merchant can
take. A phase is never marked complete because one part of it is.

Paths are relative to `backend/app` (`B`) or `frontend/src` (`F`).

## 2. Premium shop

| Requirement | Status | Where | Tests |
|---|---|---|---|
| Editorial storefront, consistent cards, portrait covers | Reused | `F/pages/ShopPage.jsx`, `F/components/products/ProductCard.jsx`, `ProductCover.jsx` | `Storefront.test.jsx` |
| Category navigation | Reused | category filter (`?category=`), `ResourcesNav` | `Storefront.test.jsx` |
| Category landing pages with their own SEO | Partial | categories are filtered shop views (`/shop?category=…`), not separate indexed pages | — |
| Search | Reused | `F/commerce/filterProducts.js` | `Storefront.test.jsx` |
| Type filter | Implemented (logic existed, no control) | `ShopPage.jsx`, `typesIn()` | "offers only shelves…" |
| Price filter | Implemented | `PRICE_BANDS` (per shown currency, no conversion) | same |
| Sorting | Reused | `SORTS` | `Storefront.test.jsx` |
| Featured, new releases, free resources, courses & masterclasses, bundles, included with membership | Implemented | `SHELVES` (facts only: "new" = first published in the last 90 days); `included_with_membership` card flag in `B/services/commerce/catalogue.py` | Storefront tests; `test_memberships.py::test_shop_cards_mark_products_included…` |
| Empty shelves hidden, empty states | Implemented / Reused | shelves shown only when non-empty; `EmptyState` | Storefront tests |
| Responsive pagination | Implemented | 12 per page, `?page=` | "pages a large catalogue…" |
| Related products | Reused | product page "You may also like" | Storefront tests |
| No fabricated reviews, bestseller claims or sales figures | Reused (verified) | no rating/review data anywhere; JSON-LD has no `aggregateRating` | Storefront test asserts it |

## 3. Product page

| Requirement | Status | Where | Tests |
|---|---|---|---|
| Two-column layout, cover, title, subtitle, edition, author, category and type, USD price, description | Reused | `F/components/products/ProductDetail.jsx` | Storefront tests |
| Buy now, Add to cart | Reused | `ProductActions.jsx` | Storefront tests |
| Free sample | Reused | samples section | existing tests |
| Delivery and refund information by the price | Implemented | `ProductDetail.jsx` (digital delivery, nothing shipped; refund policy link) | Storefront test |
| Overview, included, audience, FAQ, sample text, page count, formats | Reused | `ProductDetail.jsx` | Storefront tests |
| Outcomes, table of contents, related articles | Implemented | model + migration `b3f6d2a8c041`; `product_admin.py` (validation); `catalogue.py` (`_related_articles`: published only, editor's order, unknown slugs dropped); product page sections | `test_commerce_studio_completion.py`; Storefront test |
| Related courses | Partial | a course product links to its course; there is no separate "related courses" list | — |
| Gallery: multiple images, mockups, spreads; never cropped | Implemented | `F/components/products/ProductGallery.jsx` (object-contain, orientation detected, keyboard, thumbnails, full-size link) | Storefront test; screenshots 05 |
| Configurable edition ("2027 Edition") | Reused | `edition` field | import test |
| New fields in the product editor | Implemented | `F/admin/pages/ProductEditorPage.jsx` | `admin/Commerce.test.jsx` |
| New fields in Publishing Studio import and export | Implemented | `B/services/imports/products.py`, `exports.py` | `test_imports_products.py` |

## 4. Cart and checkout

| Requirement | Status | Where | Tests |
|---|---|---|---|
| Thumbnails | Implemented (real cover; theme cover before) | quote lines carry `cover` (`checkout.py`), `OrderSummary.jsx` | `test_cart_quote_lines_carry_the_published_cover_or_none` |
| Removal, USD breakdown, subtotal/discount/total | Reused | `OrderSummary.jsx` | Storefront, CommerceUsd tests |
| Discount controls | Reused (PR #29) | `PromotionCodeField` | promotions tests |
| Persistent cart | Reused | `cartStore` (browser storage) | Storefront tests |
| Guest checkout and recovery | Reused | guest checkout, recovery emails | `GuestCheckout.test.jsx`, `test_guest_checkout.py` |
| Already-owned protection | Reused (verified) | quote "Already in your library." | checkout tests; screenshot 08 |
| Price changes, unavailable products | Reused | quote problems, server total check | Storefront "shows the new total…" |
| Payment availability, only enabled methods | Reused | `checkout_currencies()`, configured channels | payment tests |
| Every payment state, retry | Reused | `CheckoutCompletePage.jsx` (awaiting, paid, failed, cancelled, retry) | Storefront tests |
| Responsive summary, simple mobile flow | Reused + fixed earlier in PR #29 | checkout grid | screenshots 07–08 |
| No shipping fields | Reused (verified) | — | screenshots |

## 5. Bundles

| Requirement | Status | Where | Tests |
|---|---|---|---|
| One payment grants every item, including course + download combinations | Reused (verified) | `B/services/commerce/entitlements.py` | `test_courses_learning.py::test_bundle_with_a_course_and_a_download…` (new) |
| CMS creation, item selection, USD pricing | Reused | product editor Bundle tab | catalogue tests |
| Only published items can be sold in a bundle | Implemented | `catalogue.readiness` blocks a bundle with a draft item | `test_a_bundle_cannot_be_sold_while…` |
| Duplicate-entitlement protection | Reused (verified) | owned items refused; repeated webhook adds nothing | new bundle test, checkout tests |
| Refund handling | Reused (verified) | revoking the bundle revokes every item it granted | new bundle test |
| Bundle import and export | Implemented | `includes: [slug, …]` (existing, non-archived products; draft items warned), `product-bundle-example.json` | `test_bundle_package_imports_by_slug…`, permission test |

## 6. Customer account

| Requirement | Status | Where |
|---|---|---|
| Purchases, library, learning, downloads, orders, receipts, certificates, memberships, settings | Reused | `F/commerce/pages/AccountPages.jsx`, `PurchasesPage.jsx`, `LearningPages.jsx`, `AccountMembershipPage.jsx` |
| Confirmation page reaches verified purchases at once | Reused (verified) | "Go to your library" after verification (screenshot 09) |
| Guest recovery | Reused | `/purchases` |
| Billing and support | Partial | membership billing via Paystack-hosted card update; support is the contact page (no ticket system) |

## 7. Emails

| Requirement | Status | Where | Tests |
|---|---|---|---|
| Branded, readable, mobile-friendly HTML (plain text kept) | Implemented | `B/services/commerce/email_html.py`; multipart in `B/services/mail.py` | `test_transactional_emails_have_a_safe_branded_html_version` |
| Templates: order confirmation, receipt, digital delivery, course purchase, guest recovery, payment failure, refund, membership activation/renewal/cancellation, failed renewal | Reused (all go through `commerce/emails.render`, so all now have the HTML version) | `B/services/commerce/emails.py` | existing email tests |
| Transactional separate from marketing; no auto-subscription | Reused (verified) | footer states "not a newsletter"; no sign-up | same |
| Editing templates in the CMS, previews | Deferred | wording lives in code (reviewed, versioned); a CMS editor needs its own safety review (links, merge fields) | — |

## 8. Analytics

| Requirement | Status | Where |
|---|---|---|
| Gross, refunds, net, by product, by category, by type, by currency, over time | Reused | Batch 11.2 `B/services/analytics/commerce.py` (Analytics → Commerce tab) |
| Discounts, average order value, course sales, membership revenue, new vs returning, checkout starts, payment attempts, successful purchases, failed payments, conversion, abandoned checkouts | Implemented | `B/services/commerce/analytics.py`, `GET /admin/commerce/funnel` (finance.view), Commerce Studio overview |
| Promotions | Reused | promotions report (PR #29) |
| Cart activity | Deferred (privacy) | carts live in the browser and are not tracked; shown as "not tracked" |
| Test/live separation; KES and USD never added | Implemented / Reused | mode required; per-currency rows |
| No abandoned-checkout marketing emails | Reused (verified) | counted only |

## 9. USD readiness

| Requirement | Status | Where | Tests |
|---|---|---|---|
| Counts: published products, plans, paid courses without USD | Implemented | `currency_migration.readiness()` | completion tests |
| Lists: items unavailable until priced, items needing attention | Implemented | same; Currency page "USD readiness" | `CommerceStudio.test.jsx` |
| Bulk USD editor, typed prices only, preview and confirm | Reused + extended (products with no KES price now listed) | Currency page | completion + admin tests |

## 10. Reconciliation timer

| Requirement | Status | Where | Tests |
|---|---|---|---|
| Audit the reconcile command | Reused (verified): time rules, Paystack cancellations, early webhooks; never extends access; charges nothing | `B/services/memberships/lifecycle.py` | lifecycle tests |
| Test/live separation | Implemented | Paystack is only asked about memberships of the active key's mode | `test_reconcile_never_asks_paystack_about_another_modes_subscription` |
| Production timer | Implemented (not enabled by the deployment) | `deploy/commerce-studio/install-membership-reconcile-timer.sh`, `membership-reconcile-run.sh` (runs whatever code and environment the API runs; refuses an older release) | sandbox rehearsal |
| Live recurring billing | Merchant / Deferred | refused in code; needs Paystack confirmation and approval | — |

## 11. Paystack readiness

| Requirement | Status | Where |
|---|---|---|
| International activation, USD settlement, minimums, channels, refunds, recurring, webhooks, approvals; documentation separate from the account | Implemented | `PAYSTACK-READINESS.md` |
| Confirming TPA's own account settings | Merchant | Paystack Dashboard steps listed there |

## 12. Publication workflow

| Requirement | Status |
|---|---|
| Editor, Publishing Studio import, export | Implemented (outcomes, contents, related articles, galleries, bundles, USD prices) |
| Reusable templates | Reused: saved product templates are built from the export, so they include the new fields and `includes:` |
| Previews | Reused: the admin preview uses the same `ProductDetail` |
| Validation, import history, undo | Reused + tested for bundles |
| Downloadable examples | Implemented: `product-package.zip` (new fields), `product-bundle-example.json` |

## 13–14. Screenshots and checks

See `TEST-RESULTS.md`. CodeQL, PostgreSQL, dependency audit and secret scanning run in CI;
the known Pillow advisory (no fixed release) is reported, not suppressed.
