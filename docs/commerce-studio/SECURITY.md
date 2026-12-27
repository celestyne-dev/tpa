# Security and financial integrity

| Area                              | Status                                                                                                                                                                               |
| --------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Webhook signatures                | HMAC-SHA512 of the raw body, constant-time; optional IP allowlist                                                                                                                    |
| Replay / duplicates               | Dedupe keys on events; unique provider transaction ids; idempotent fulfilment                                                                                                        |
| Amount, currency, reference, mode | Verified against the order on every payment                                                                                                                                          |
| Test/live isolation               | Mode stored on orders, payments, redemptions; reports separate                                                                                                                       |
| Prices and discounts              | Server-side only; `expected_total_minor` must match; tampered totals → 409                                                                                                           |
| Coupon concurrency                | Conditional UPDATE for global limit; per-customer re-check in the transaction                                                                                                        |
| Negative totals                   | Impossible (discount ≤ eligible lines; total ≥ provider minimum; DB check)                                                                                                           |
| Guest privacy                     | Promotion limits use the buyer record but ownership is never revealed                                                                                                                |
| Authorisation                     | Existing permissions; USD confirmation and payment mode Super Admin only                                                                                                             |
| Secrets                           | Never in the database or logs; payloads sanitised                                                                                                                                    |
| Dependencies                      | `pip-audit`: Pillow 13.0.0 CVE-2026-137940 (ImageMath integer overflow; affects Pillow ≤ 13.1.0; no fixed release found; TPA does not use ImageMath). Not suppressed. `npm audit`: 0 |

Needs professional review (not claimed): sales tax/VAT on digital goods for international
buyers, invoicing requirements, consumer refund rules per jurisdiction. Receipts state they
are not tax invoices.
