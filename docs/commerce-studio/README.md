# Commerce Studio (2027)

Commerce Studio turns TPA's existing commerce system into a USD-first international shop and
adds what was missing. It builds on Batch 05–17 (products, private files, guest checkout,
Paystack, refunds, memberships); nothing that worked was rebuilt.

| Document                                                 | What it covers                                                                              |
| -------------------------------------------------------- | ------------------------------------------------------------------------------------------- |
| [AUDIT.md](AUDIT.md)                                     | Phase 0 feature matrix with code evidence, gaps found                                       |
| [ARCHITECTURE.md](ARCHITECTURE.md)                       | Currency policy, promotions engine, data model, API and screen inventory, permission matrix |
| [USD-CURRENCY-MIGRATION.md](USD-CURRENCY-MIGRATION.md)   | Moving KES prices to USD safely                                                             |
| [PAYMENT-PROVIDERS.md](PAYMENT-PROVIDERS.md)             | What Paystack supports, for Kenya, for this account; other providers                        |
| [PRODUCT-IMPORTS.md](PRODUCT-IMPORTS.md)                 | Product packages with USD prices                                                            |
| [ADMIN-GUIDE.md](ADMIN-GUIDE.md)                         | Using Commerce Studio                                                                       |
| [CHECKOUT-GUIDE.md](CHECKOUT-GUIDE.md)                   | What shoppers see, every state                                                              |
| [MEMBERSHIPS.md](MEMBERSHIPS.md)                         | Memberships in USD and recurring billing status                                             |
| [SECURITY.md](SECURITY.md)                               | Financial integrity and security review                                                     |
| [TEST-RESULTS.md](TEST-RESULTS.md)                       | Tests, CI, responsive checks, deployment rehearsal                                          |
| [DEPLOYMENT.md](DEPLOYMENT.md)                           | Production deployment                                                                       |
| [PRODUCTION-VERIFICATION.md](PRODUCTION-VERIFICATION.md) | Read-only checks after deploying                                                            |
| [ROLLBACK.md](ROLLBACK.md)                               | Rolling back                                                                                |
| [PROGRESS.md](PROGRESS.md)                               | Phases, what was done, what was deferred and why, live-payment checklist                    |
| [REQUIREMENTS-MATRIX.md](REQUIREMENTS-MATRIX.md)         | Pre-merge acceptance matrix: implemented, reused, partial, deferred, merchant-blocked       |
| [PAYSTACK-READINESS.md](PAYSTACK-READINESS.md)           | Paystack documentation vs TPA's account vs TPA's code; merchant actions                     |

**Safe by default.** The deployment changes no payment setting: checkout stays in its current
mode, USD cannot be charged until a Super Admin confirms that Paystack enabled it, and no
price is converted.
