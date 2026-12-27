# Paystack readiness (USD-first commerce)

Live checkout stays **closed**. Nothing in this release enables live payments, live
recurring billing or USD charging. This page separates three things that are easy to mix up:

- **Paystack documentation:** what Paystack says is possible for a Kenya-based business.
- **TPA's Paystack account:** what is actually enabled for TPA. Only the merchant can see
  this (Paystack Dashboard). The code does not know, and never assumes.
- **TPA's code:** what the platform does, tested with a simulated Paystack only.

Researched 2026-12-27 from Paystack's public docs and support centre (links at the end).
Paystack can change these terms; check the Dashboard before going live.

## 1. Requirements and their status

| Topic                  | What Paystack's documentation says                                                                                                                                                                                                                  | TPA's Paystack account                                                                                     | TPA's code                                                                                                                                                                                                |
| ---------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| International payments | A business asks for them when it registers; they are granted at activation if compliance is complete. Otherwise, request them later under Settings → Preferences ("Request international payments").                                                | **Unknown.** Check Settings → Preferences: the "Accept international payments" box is ticked when enabled. | Not needed to run in KES. Needed before USD can be offered.                                                                                                                                               |
| Accepting USD (Kenya)  | Kenya-based businesses can accept KES and USD. Only Kenya and Nigeria businesses can be paid out in USD.                                                                                                                                            | **Unknown.**                                                                                               | USD prices exist; USD checkout stays off until a Super Admin records the confirmation (Commerce Studio → Payments → Currency confirmations).                                                              |
| USD settlement account | Kenya: a USD bank account domiciled in a Kenyan bank, added under Settings → Accounts ("Add USD account").                                                                                                                                          | **Unknown.**                                                                                               | Nothing to configure in TPA.                                                                                                                                                                              |
| Minimum amount         | USD 2.00 and KES 3.00 per transaction (API docs).                                                                                                                                                                                                   | n/a                                                                                                        | Enforced: discounts can never take a total below the minimum.                                                                                                                                             |
| Channels               | Card (Visa, Mastercard, American Express in Kenya), M-PESA and other local channels; availability varies by currency.                                                                                                                               | **Unknown** which channels are enabled.                                                                    | TPA sends only the channels enabled in Payment settings (production today: card). USD is card-only in practice; show only enabled methods.                                                                |
| Refunds in USD         | Full or partial refunds via Dashboard or API; the amount cannot exceed the transaction. Refunds are funded from pending payouts first. Card refunds take several business days. Results arrive by webhook (`refund.processed`, `refund.failed`, …). | n/a                                                                                                        | Refunds are recorded in the order's own currency; access is revoked only when Paystack confirms (when revocation is chosen). Manual-review refunds never pretend to be paid back.                         |
| Recurring billing      | Subscriptions and plans charge **cards only** (plus Direct Debit in Nigeria). A plan has its own currency.                                                                                                                                          | **Unknown** whether USD plans are accepted for TPA.                                                        | Membership renewal works in **test mode only**; live membership checkout is refused in code (`memberships/billing.py`). USD recurring is unverified and stays off.                                        |
| Webhook                | One webhook URL per mode (test/live), set in Settings → API Keys & Webhooks; requests are signed with HMAC-SHA512 using the secret key.                                                                                                             | Test URL configured (production audit, 2026-12-26). Live: **not checked**.                                 | `POST /api/v1/payments/paystack/webhook`; signature checked; the event's `domain` (test/live) must match the order's mode; amount and currency are verified again with Paystack before access is granted. |
| Test vs live keys      | Test keys (`sk_test_…`) see only test data; live keys only live data.                                                                                                                                                                               | Test mode in production (audit).                                                                           | Mode comes from the key prefix. Reports and the funnel never mix modes. Reconciliation only asks Paystack about memberships of the active key's mode.                                                     |

## 2. The order for enabling and testing USD

The USD confirmation in TPA is **one setting for both modes** (test and live). TPA refuses
to start any USD payment, even a test-mode one, until it is ticked. Paystack, in turn,
refuses USD for a business it has not enabled ("Currency not supported by merchant"). So the
order matters:

1. **Paystack (you):** Settings → Preferences: check that international payments are
   enabled, or request them. Settings → Accounts: add the USD settlement account (a USD
   account in a Kenyan bank) and wait for Paystack's written approval.
2. **Paystack support (you):** ask in writing whether USD **subscription plans** are
   supported for TPA's business and which channels accept USD.
3. **TPA, Super Admin:** Commerce Studio → Payments → Currency confirmations: tick
   _Paystack has enabled US dollar payments_. Do this only after step 1. It is recorded
   in the audit log. Checkout stays in **test** mode and closed to the public.
4. **TPA, Super Admin:** Payment settings → currencies: add USD. Now USD can be paid, but
   only by customer accounts marked as **test accounts** (test mode never sells to ordinary
   customers or guests in production).
5. **Test purchase (you, with a test account):** buy one product in USD with a Paystack
   **test card**. Check the payment, webhook, library download, receipt email and a test
   refund. Then repeat with a discount code. Commerce Studio → Overview → Checkout funnel
   (Test) shows the attempt.
6. **If step 5 fails** with "Currency not supported", untick the confirmation from step 3.
   USD stops at once; nothing was charged.
7. **Going live** needs a separate approval: live keys, live webhook URL,
   `PAYMENTS_LIVE_ALLOWED=true`, the live attestations, checkout switched to Live, then one
   small real purchase and refund. Live recurring billing needs its own validation and
   approval later (it is refused in code until then).

## 3. What is verified and what isn't

- **Verified (simulated):** amount/currency/mode verification, webhooks, refunds,
  promotions, minimum amounts, bundle entitlements, guest checkout, membership lifecycle
  (test mode), reconciliation's test/live guard. See `TEST-RESULTS.md`.
- **Not verified:** any real Paystack transaction in USD, TPA's account settings, USD
  recurring plans, channel availability for USD.

## Sources

- Paystack support: Enabling international payments (currencies by country, USD payouts,
  Kenyan USD account, Dashboard preferences):
  <https://support.paystack.com/hc/en-us/articles/360009973799>
- Paystack support: How to turn on international payments:
  <https://support.paystack.com/hc/en-us/articles/360009882000>
- Paystack docs: Refunds: <https://paystack.com/docs/payments/refunds/>
- Paystack support: Initiating and completing a refund:
  <https://support.paystack.com/hc/en-us/articles/360009882120>
- Paystack docs: Subscriptions (card and Nigerian Direct Debit only):
  <https://paystack.com/docs/payments/subscriptions/>
- Paystack support: Subscriptions and plans (card only):
  <https://support.paystack.com/hc/en-us/articles/360009881520>
- Paystack docs: Plans API (plan currency): <https://paystack.com/docs/api/plan/>
- Paystack blog: Paystack live in Kenya (channels: cards incl. American Express, M-PESA,
  Apple Pay): <https://paystack.com/blog/company-news/kenya>
