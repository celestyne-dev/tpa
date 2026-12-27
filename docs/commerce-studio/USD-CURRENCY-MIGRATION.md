# Moving prices from KES to USD

After the release the shop shows **USD** first. Items priced only in KES show "Price coming
soon" until they have a USD price. Nothing is converted for you.

1. Open **Commerce Studio › Currency**. It lists every product and membership price that is in
   KES, with its current USD price (if any) and how many unpaid checkouts still use KES.
2. Optionally type a rate (KES per USD, e.g. `129.50`) and press **Show suggestions**. Each row
   then offers a suggested figure; it is only a suggestion.
3. Type the USD selling price you want for each row (e.g. `19.99`).
4. Choose whether to **deactivate the KES price** (leave unticked to keep KES as a second
   currency; set Settings › Shop › _Optional second currency_ to KES to show it).
5. **Preview**, check every line (warnings show prices below Paystack's USD 2.00 minimum), then
   **Confirm and save**. If anything changed since the preview, you are asked to preview again.

What never changes: orders, payments, refunds, receipts and subscription records keep their
amount and currency. Unpaid checkouts keep the price they were created with. Each save is
recorded in the audit log (`commerce.currency_migration`) and in the product's history.
Membership prices are immutable: a new USD plan price is added; the KES price is retired only
if you chose to deactivate it.
