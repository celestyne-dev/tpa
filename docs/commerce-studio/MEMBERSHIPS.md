# Memberships

- Plan prices may be set in the shop currencies (USD first, KES if chosen). Prices are
  immutable; the Currency screen adds USD prices and can retire KES ones.
- Renewals: Paystack card authorisations, **test mode only** (unchanged safeguard in
  `services/memberships/billing.py`). Live recurring billing needs validation and explicit
  authorisation.
- Reconciliation: `flask --app wsgi memberships reconcile` (grace periods, endings,
  cancellations confirmed with Paystack, early webhooks retried; never extends access, charges
  nothing). Paystack is only asked about memberships of the active key's mode (test or live).
  Production timer: `deploy/commerce-studio/install-membership-reconcile-timer.sh`, installed
  separately from the deployment, after approval. The deployment never installs it.
- Membership discounts are not applied to subscriptions (deferred: Paystack charges the plan
  amount on renewal).
- Standalone purchases are never revoked when a membership ends.
