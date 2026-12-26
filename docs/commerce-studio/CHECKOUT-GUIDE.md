# Checkout guide

- Prices read `$19.99` (screen readers hear "19.99 US dollars"); the summary shows each line,
  any discount, and **Total in USD**.
- **Discount code:** "Have a discount code?" → type → Apply. The server checks it; errors are
  plain ("This code has expired.", "This code needs an order of at least USD 50.00.").
- **Guest or account:** guests need only an email; account checkout unchanged.
- **States:** checkout closed ("Checkout isn't open"), currency not payable yet ("Payment in USD
  is not available yet. No payment is taken."), test mode badge, price changed (new total shown,
  nothing charged), Paystack hosted payment, pending/verified/failed/cancelled on the return
  page, retry for failed payments, repeated clicks safe (idempotency key).
- Access is granted only after the server verifies the payment with Paystack.
- Phones: single column, order summary below, no horizontal scrolling from 320px.
