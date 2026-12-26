# Memberships

- Plan prices may be set in the shop currencies (USD first, KES if chosen). Prices are
  immutable; the Currency screen adds USD prices and can retire KES ones.
- Renewals: Paystack card authorisations, **test mode only** (unchanged safeguard in
  `services/memberships/billing.py`). Live recurring billing needs validation and explicit
  authorisation.
- Reconciliation: `flask --app wsgi memberships reconcile`; a timer example is in
  `deploy/systemd/tpa-membership-reconcile.{service,timer}.example`. It is not installed by the
  deployment; install it when billing is opened.
- Membership discounts are not applied to subscriptions (deferred: Paystack charges the plan
  amount on renewal).
- Standalone purchases are never revoked when a membership ends.
