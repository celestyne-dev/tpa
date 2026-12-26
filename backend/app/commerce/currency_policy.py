"""Which currencies the shop prices in, shows and may charge in (Commerce Studio 2027).

Three separate ideas, never mixed:

- **Catalogue currencies** — what prices are entered and shown in. The *primary* currency
  (Settings › Shop, default USD) plus an optional *secondary* currency (e.g. KES). A
  product shows the price set for the shopper's currency; nothing is ever converted.
- **Charge ceiling** — ``CHARGE_CURRENCIES`` (deployment): the currencies the code may
  ever send to a payment provider. Default ``USD,KES``.
- **Checkout currencies** — what can actually be paid right now: enabled in Payment
  settings, supported by the provider, inside the ceiling, a catalogue currency and, for
  currencies the merchant account must be approved for (USD on Paystack Kenya), confirmed
  by a Super Admin (``payments.currency_confirmations``). See ``payments/config.py``.

A USD price is therefore shown but cannot be bought until USD checkout is really
available; the shop never charges KES while showing a USD price.
"""

from __future__ import annotations

from flask import current_app

from .currency import CURRENCIES

PRIMARY_KEY = "shop.primary_currency"
SECONDARY_KEY = "shop.secondary_currency"
# Currencies a merchant must have enabled on the provider account before they can be
# charged (Paystack: USD needs international payments and an approved USD account).
NEEDS_MERCHANT_CONFIRMATION = frozenset({"USD"})


def charge_ceiling() -> tuple[str, ...]:
    return tuple(c for c in (current_app.config.get("CHARGE_CURRENCIES") or ()) if c in CURRENCIES)


def _setting(key: str):
    from ..services.settings_service import get_values

    try:
        return get_values().get(key)
    except Exception:  # noqa: BLE001 - settings unavailable (e.g. during migrations)
        return None


def primary_currency() -> str:
    ceiling = charge_ceiling() or ("USD",)
    value = str(_setting(PRIMARY_KEY) or "").upper()
    if value in ceiling:
        return value
    default = str(current_app.config.get("DEFAULT_PRIMARY_CURRENCY") or "USD").upper()
    return default if default in ceiling else ceiling[0]


def secondary_currency() -> str | None:
    primary = primary_currency()
    value = str(_setting(SECONDARY_KEY) or "").upper()
    return value if value and value != primary and value in charge_ceiling() else None


def catalogue_currencies() -> list[str]:
    """Primary first, then the optional secondary currency."""
    out = [primary_currency()]
    second = secondary_currency()
    if second:
        out.append(second)
    return out
