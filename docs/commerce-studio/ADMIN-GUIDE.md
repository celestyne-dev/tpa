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

## Administrator checklist after the deployment

1. Run the read-only verification (`verify-commerce-studio.sh`) and keep its output.
2. **Commerce Studio → Currency → USD readiness:** for every item listed as unavailable,
   type its USD price, preview, then confirm. Nothing is converted for you. Decide whether to
   keep KES as an optional second currency (_Deactivate the KES price_ unticked) or retire
   it.
3. Membership plans and paid courses listed without USD: add a USD price to the plan, or to
   the course's product.
4. **Settings → Shop:** primary currency is US dollars by default. Set _Optional second
   currency_ to KES only if you want shoppers to choose shillings.
5. **Payments:** follow the USD order in PAYSTACK-READINESS.md. Keep checkout in test mode
   and closed to the public until you approve going live.
6. Mark staff test buyers as **test accounts** (Customers → customer → Test account). Only
   they can buy in test mode.
7. **Promotions:** pause anything not meant for launch. Discounts never take a total below
   USD 2.00 / KES 3.00.
8. **Products:** for new titles, fill in outcomes, contents and related articles, upload
   preview pages to the gallery, and check the page in Preview before publishing.
9. **Optional, separate approval:** install the membership reconciliation timer
   (DEPLOYMENT.md).
