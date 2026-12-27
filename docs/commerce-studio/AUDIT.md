# Phase 0 — Commerce audit (evidence, not assumptions)

Baseline: `main` at `6f174fd` (backend code identical to production `b2d01ac`), database
revision `d8f3a6b1c274`. Paystack test mode, checkout closed, KES charge currency, card channel,
guest checkout on (production audit).

## Feature matrix

| Area                        | State before                                                                                          | Evidence                                                           | Gap / action                                             |
| --------------------------- | ----------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------ | -------------------------------------------------------- |
| Money representation        | Integer minor units + ISO code, no floats, no conversion                                              | `app/commerce/currency.py`                                         | Kept                                                     |
| Product prices              | One regular + one promotional price per currency, scheduled promos                                    | `models/commerce.py` `ProductPrice`                                | Kept                                                     |
| Charge currency             | **KES only**, hard-coded                                                                              | `config/__init__.py` `CHARGE_CURRENCIES = ("KES",)`                | Replaced by a USD-first policy (Phase 1)                 |
| Display currency            | = charge currency (KES)                                                                               | `catalogue.display_currencies()`                                   | Primary/secondary shop currencies                        |
| Approximate USD             | Display-only KES→USD estimate                                                                         | `site_service.usd_estimate`                                        | Kept for a KES-first shop only                           |
| Storefront                  | Search, filters, sort, collections, honest availability                                               | `pages/ShopPage.jsx`, `filterProducts.js`                          | Prices now `$19.99`                                      |
| Product page                | Description, files, FAQs, related, JSON-LD offers only when purchasable                               | `components/products/ProductDetail.jsx`, `utils/structuredData.js` | Kept                                                     |
| Cart                        | Browser cart of ids; server quote for every change                                                    | `cartStore.js`, `POST /cart/quote`                                 | Discounts shown                                          |
| Already owned / unavailable | Reported per line by the server                                                                       | `checkout.quote`                                                   | Kept                                                     |
| Checkout                    | Signed-in or guest; terms + 18+; idempotency key; server total must match                             | `checkout.create_order`                                            | Discount codes; honest currency message; phone width fix |
| Guest checkout              | Hashed order tokens, emailed access links, claiming                                                   | `services/commerce/guest.py`                                       | Kept                                                     |
| Paystack                    | Hosted checkout; verify amount/currency/reference/domain; signed webhooks, dedupe, sanitised payloads | `payments/paystack.py`, `services/commerce/payments.py`            | Kept; USD needs merchant confirmation                    |
| Idempotent fulfilment       | Conditional UPDATE + unique keys; PostgreSQL concurrency test                                         | `payments.apply_verified`                                          | Promotion redemption added inside it                     |
| Refunds                     | Provider or manual, never self-confirmed                                                              | `order_admin` refunds                                              | Kept                                                     |
| Entitlements / downloads    | Short-lived hashed tokens, limits, audit                                                              | `downloads.py`, `entitlements.py`                                  | Kept                                                     |
| Courses                     | Course product grants course access                                                                   | `courses/learning.sync_for_order`                                  | Kept                                                     |
| Memberships                 | Plans, immutable prices, test-mode card renewals, grace, reconcile command                            | `services/memberships/*`, `flask memberships reconcile`            | Plan currencies follow the shop currencies               |
| Emails                      | Plain-text receipts, confirmation, failure, downloads, guest access, refund; delivery log             | `services/commerce/emails.py`                                      | Discount line added                                      |
| Reports                     | Per currency, live/test separate, CSV                                                                 | `order_admin.revenue_report`                                       | Discounts per currency added                             |
| Discounts / coupons         | **None** (`orders.discount_minor` always 0)                                                           | `checkout.create_order`                                            | New promotions engine (Phase 6)                          |
| Commerce admin              | Separate screens in the Commerce menu                                                                 | `admin/navigation.js`                                              | Commerce Studio hub (Phase 8)                            |
| Product imports             | `tpa.product/1` packages, drafts, private files, undo                                                 | `services/imports/products.py`                                     | USD `price:` shorthand                                   |
| Deployment                  | Quotes Studio backend override + frontend-only worker override                                        | `deploy/quotes-studio`, `deploy/quote-collection-layout`           | New combined deployment (Phase 16)                       |

## Defects found

1. `dropins()` in the reused deployment helper fails under `pipefail` when a systemd
   directory has no drop-ins, silently truncating the override list in a process
   substitution (the ordering check stopped safely). Fixed in `deploy/commerce-studio`.
2. Checkout overflowed by 18px at 320–390px (grid column grew to its content). Fixed.
3. No way to set USD prices for KES-priced items without editing each product by hand. Added
   the Currency screen.

## Provider facts (see PAYMENT-PROVIDERS.md)

Paystack supports USD for Kenya-based businesses only when international payments are enabled
and a USD settlement account is approved; minimum USD 2.00 per transaction. Whether this
merchant account has it is unknown to the code and is therefore a Super Admin confirmation.
