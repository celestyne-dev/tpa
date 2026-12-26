# Commerce Studio admin guide

Open **Commerce › Commerce Studio** (`/admin/commerce`). Tabs appear according to your role.

- **Overview:** live revenue per currency (test payments excluded), prices still needed in
  USD, active promotions.
- **Products, Categories & collections, Bundles, Orders & refunds, Customers, Entitlements,
  Memberships, Reports, Payments, Import & export:** the existing screens.
- **Promotions:** create a code (e.g. `WELCOME10`) or an automatic discount; percentage or a
  fixed amount in one currency; limit it by dates, minimum order, products, categories,
  product types, total uses, uses per customer or first purchase. Once used, a promotion's
  code and value are fixed: pause it and **Duplicate** to change them. **Results** shows paid
  orders and discount given per currency, live and test separately.
- **Currency:** see USD-CURRENCY-MIGRATION.md.
- **Payments (Super Admin):** tick _Paystack has enabled US dollar payments for this business_
  only after Paystack confirms it; then USD can be enabled under currencies. Unticking it stops
  USD at once.

Sensitive actions (refunds, entitlement changes, payment mode, currency confirmation) keep
their confirmations and are written to the audit log.
