# Payment providers

| Question                   | Answer                                                                                                         | Source                                              |
| -------------------------- | -------------------------------------------------------------------------------------------------------------- | --------------------------------------------------- |
| Does Paystack support USD? | Yes, in Kenya and Nigeria                                                                                      | Paystack API docs, supported currencies             |
| For Kenyan merchants?      | Yes: Kenya-based businesses can accept KES and USD                                                             | Paystack support, "Enabling international payments" |
| Conditions                 | International payments enabled for the business, and a USD settlement (domiciliary) account added and approved | Paystack support                                    |
| Minimums                   | USD 2.00, KES 3.00 per transaction                                                                             | Paystack API docs                                   |
| Enabled for TPA's account? | **Unknown to the code.** The Super Admin confirms it in Payment settings                                       | —                                                   |
| Implemented in TPA         | USD and KES orders, amount/currency verified on every payment                                                  | `payments/paystack.py`                              |
| Verified by real testing   | Simulated tests only (fake Paystack API). A real test-mode USD payment is on the live checklist                | —                                                   |

If Paystack hasn't enabled USD, a USD payment fails with "Currency not supported"; TPA
prevents that by not offering USD checkout until it is confirmed, and never charges KES while
showing a USD price.

**Other providers.** Stripe, PayPal and Flutterwave were considered, not implemented. Each
needs its own eligibility check for a Kenya-based business (onboarding country, settlement
currency and account, payout bank), a business decision, merchant approval, and its own
integration and tests. The provider interface (`payments/base.py`) already keeps provider code
separate from orders and reports, so a second provider can be added later without changing
them. Check each provider's current country list before deciding.

Recurring billing: memberships renew with Paystack card authorisations in **test mode only**;
live recurring billing stays blocked until separately validated and authorised.
