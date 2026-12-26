# Architecture

## Currency policy (`app/commerce/currency_policy.py`, `app/payments/config.py`)

- **Catalogue currencies:** Settings › Shop › _Primary shop currency_ (default **USD**) and
  _Optional second currency_ (default none). Prices are entered per currency and never
  converted.
- **Charge ceiling:** `CHARGE_CURRENCIES` (env, default `USD,KES`): what the code may ever send
  to a provider.
- **Checkout currencies:** enabled in Payment settings ∩ supported by Paystack ∩ ceiling ∩
  catalogue currencies ∩ confirmed (USD needs `payments.currency_confirmations.USD`, set by a
  Super Admin). `GET /shop/status` reports `currencies` and `unavailable_currencies`.
- A USD price is shown but can't be bought until USD is payable; the quote warns "Payment in
  USD is not available yet. No payment is taken." KES is never charged instead.
- Orders are single-currency; order items snapshot price and currency; reports never add
  currencies.

## Promotions (`app/services/commerce/promotions.py`, `app/models/promotions.py`)

- `promotions`: percentage (basis points) or fixed amount in one currency; scope all /
  products / categories / product types; dates; minimum subtotal; first purchase only; global
  and per-customer limits; status draft/active/paused/archived; automatic or code.
- `promotion_redemptions`: one per order (unique), `reserved → redeemed | released`.
- Stacking: one promotion per order; an entered code replaces automatic ones; the largest
  automatic discount wins.
- Discount shared across eligible lines in whole cents (`order_items.line_total_minor` is after
  the share, `unit_amount_minor` is the price). Totals never below Paystack's minimum.
- Concurrency: conditional `UPDATE … redemption_count < max_redemptions`; per-customer limit
  re-checked after insert in the same transaction.

## Migration `a9e4c7b2d518` (additive)

New tables `promotions`, `promotion_redemptions`; `orders.promotion_id` (nullable FK, SET NULL)
and `orders.promotion_code` (server default `''`). The previous release ignores them.

## API inventory (new or changed)

| Method    | Path                                                                    | Permission                                  |
| --------- | ----------------------------------------------------------------------- | ------------------------------------------- |
| POST      | `/api/v1/cart/quote` (+ `promotion_code`)                               | public                                      |
| POST      | `/api/v1/checkout`, `/checkout/guest` (+ `promotion_code`)              | customer / guest                            |
| GET       | `/api/v1/shop/status` (+ `unavailable_currencies`)                      | public                                      |
| GET/POST  | `/api/v1/admin/promotions`                                              | products.view / products.manage_prices      |
| GET/PATCH | `/api/v1/admin/promotions/<id>`                                         | products.view / products.manage_prices      |
| POST      | `/api/v1/admin/promotions/<id>/duplicate`                               | products.manage_prices                      |
| GET       | `/api/v1/admin/promotions/report?mode=live                              | test`                                       | finance.view |
| GET       | `/api/v1/admin/commerce/currency-migration?source=KES&target=USD&rate=` | products.view                               |
| POST      | `/api/v1/admin/commerce/currency-migration/preview`                     | products.view (+ price permissions per row) |
| POST      | `/api/v1/admin/commerce/currency-migration/apply`                       | products.manage_prices / memberships.manage |
| PUT       | `/api/v1/admin/payments/currency-confirmations`                         | payments.configure (Super Admin)            |
| GET       | `/api/v1/admin/payments/settings` (+ `currency_status`)                 | payments.configure                          |
| GET       | `/api/v1/admin/reports/revenue` (+ discounts per currency)              | finance.view                                |

## CMS screen inventory

`/admin/commerce` (overview), `/admin/commerce/promotions`, `/admin/commerce/currency`, plus
tabs to the existing products, collections, bundles, orders & refunds, customers,
entitlements, memberships, reports, payments and product import screens.

## Public routes

Unchanged: `/shop`, `/shop/collections/:slug`, `/shop/:slug`, `/cart`, `/checkout`,
`/checkout/complete`, `/purchases`, `/account/*`. Private pages stay `noindex`.

## Permission matrix (no new permissions; no RBAC re-sync needed)

| Action                                           | Permission                     | Roles with it by default                                                 |
| ------------------------------------------------ | ------------------------------ | ------------------------------------------------------------------------ |
| View promotions, currency overview               | products.view                  | Super Admin, Administrator, Product, Orders, Support, Finance, Marketing |
| Create/edit/duplicate promotions; set USD prices | products.manage_prices         | Super Admin, Administrator, Product Manager                              |
| Migrate membership prices                        | memberships.manage             | Super Admin, roles with membership management                            |
| Promotion results, revenue                       | finance.view                   | Super Admin, Administrator, Finance Manager                              |
| Confirm USD on Paystack, payment mode            | payments.configure (sensitive) | Super Admin only                                                         |
