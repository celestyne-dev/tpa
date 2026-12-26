"""Commerce Studio 2027: USD is the primary shop currency.

These tests run the production currency policy: USD and KES inside the charge ceiling,
USD shown first, no second currency unless chosen, and USD only payable once a Super
Admin has confirmed that Paystack enabled it for the business. They also cover the safe
KES → USD price migration (preview, stale preview, confirmation, audit, history kept).
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.extensions import db
from app.models import AuditLog, Order, Product, ProductPrice

from .test_commerce_catalogue import _sellable
from .test_commerce_checkout import _checkout, _public_id, shop  # noqa: F401

PAYMENTS = "/api/v1/admin/payments/settings"
CONFIRM = "/api/v1/admin/payments/currency-confirmations"
MIGRATION = "/api/v1/admin/commerce/currency-migration"
SETTINGS = "/api/v1/admin/settings"


@pytest.fixture()
def ushop(shop):  # noqa: F811
    """The shop as production will run it after the 2027 release."""
    cfg = shop["app"].config
    cfg["CHARGE_CURRENCIES"] = ("USD", "KES")
    cfg["DEFAULT_SECONDARY_CURRENCY"] = ""
    cfg["PAYMENTS_ASSUME_CURRENCIES_CONFIRMED"] = False
    cfg["PAYMENTS_TEST_CHECKOUT_PUBLIC"] = True
    return shop


def _shop_payload(client):
    return client.get("/api/v1/site").get_json()["data"]["shop"]


def _status(client):
    return client.get("/api/v1/shop/status").get_json()["data"]


def test_usd_is_shown_first_and_kes_only_when_chosen(ushop, client):
    payload = _shop_payload(client)
    assert payload["display_currencies"] == ["USD"] and payload["primary_currency"] == "USD"
    assert payload["usd_estimate"] is None  # nothing to estimate in a USD-first shop
    res = ushop["admin"].patch(SETTINGS, {"values": {"shop.secondary_currency": "KES"}})
    assert res.status_code == 200, res.get_json()
    assert _shop_payload(client)["display_currencies"] == ["USD", "KES"]
    # The secondary currency can never equal the primary one.
    ushop["admin"].patch(SETTINGS, {"values": {"shop.primary_currency": "KES"}})
    assert _shop_payload(client)["display_currencies"] == ["KES"]


def test_unconfirmed_usd_is_shown_but_never_charged(ushop, client):
    status = _status(client)
    assert "USD" not in status["currencies"]
    assert status["unavailable_currencies"] == ["USD"]
    before = len(ushop["paystack"].transactions)
    res = _checkout(ushop["shopper"], [ushop["public_id"]], currency="USD")
    assert res.status_code in (400, 403, 409, 422), res.get_json()
    assert len(ushop["paystack"].transactions) == before  # nothing sent to Paystack
    # Nor is the shopper silently charged in KES instead.
    with ushop["app"].app_context():
        assert db.session.scalar(select(Order).where(Order.currency == "KES")) is None


def test_usd_needs_a_super_admin_confirmation_before_it_can_be_enabled(ushop, client):
    admin = ushop["admin"]
    admin.patch(PAYMENTS, {"currencies": []})
    res = admin.patch(PAYMENTS, {"currencies": ["USD"]})
    assert res.status_code == 400
    assert "Confirm first" in str(res.get_json())
    assert admin.put(CONFIRM, {"currency": "USD", "confirmed": True}).status_code == 200
    assert admin.patch(PAYMENTS, {"currencies": ["USD"]}).status_code == 200
    status = admin.get(PAYMENTS).get_json()["data"]["currency_status"]
    usd = next(s for s in status if s["currency"] == "USD")
    assert usd["primary"] and usd["confirmed"] and usd["enabled"] and usd["payable_now"]
    res = _checkout(ushop["shopper"], [ushop["public_id"]], currency="USD")
    assert res.status_code == 201, res.get_json()
    ref = res.get_json()["data"]["order"]["payment"]["reference"]
    tx = ushop["paystack"].transactions[ref]
    assert (tx["currency"], tx["amount"]) == ("USD", 1500)
    # Withdrawing the confirmation stops USD charges at once.
    assert admin.put(CONFIRM, {"currency": "USD", "confirmed": False}).status_code == 200
    assert "USD" not in admin.get(PAYMENTS).get_json()["data"]["settings"]["currencies"]
    assert "USD" not in _status(client)["currencies"]
    with ushop["app"].app_context():
        assert db.session.scalar(
            select(AuditLog).where(AuditLog.action == "payments.currency_confirmation")
        )


def test_kes_cannot_be_charged_unless_it_is_a_chosen_shop_currency(ushop, client):
    ushop["admin"].patch(PAYMENTS, {"currencies": ["KES"]})
    res = _checkout(ushop["shopper"], [ushop["public_id"]], currency="KES")
    assert res.status_code in (400, 403, 409, 422)
    ushop["admin"].patch(SETTINGS, {"values": {"shop.secondary_currency": "KES"}})
    res = _checkout(ushop["shopper"], [ushop["public_id"]], currency="KES")
    assert res.status_code == 201, res.get_json()
    assert res.get_json()["data"]["order"]["total"]["currency"] == "KES"


def _kes_only(admin, title, kes=325000):
    product = _sellable(admin, title, currency="KES", price=kes)
    return product


def test_currency_migration_previews_confirms_and_keeps_history(ushop, client):
    admin, app = ushop["admin"], ushop["app"]
    product = _kes_only(admin, "Quiet Strength Journal")
    public_id = _public_id(app, product["id"])
    # An existing KES order (open checkout) keeps its own snapshot whatever happens later.
    admin.patch(SETTINGS, {"values": {"shop.secondary_currency": "KES"}})
    admin.patch(PAYMENTS, {"currencies": ["KES"]})
    res = _checkout(ushop["shopper"], [public_id], currency="KES")
    assert res.status_code == 201, res.get_json()
    order_id = res.get_json()["data"]["order"]["id"]

    view = admin.get(f"{MIGRATION}?rate=129.50").get_json()["data"]
    row = next(r for r in view["products"] if r["id"] == public_id)
    assert row["target"] is None and row["source"]["amount_minor"] == 325000
    assert row["suggested"]["amount"] == "25.10"  # only a suggestion: 3250 / 129.50
    assert row["open_orders"] == 1 and view["missing_target"] >= 1

    rows = [{"kind": "product", "id": public_id, "amount": "24.99"}]
    preview = admin.post(f"{MIGRATION}/preview", {"rows": rows}).get_json()["data"]
    assert preview["rows"][0]["after"]["amount_minor"] == 2499
    # No confirmation, or a stale preview, changes nothing.
    res = admin.post(
        f"{MIGRATION}/apply", {"rows": rows, "preview_token": preview["preview_token"]}
    )
    assert res.status_code == 400
    with app.app_context():
        p = db.session.scalar(select(Product).where(Product.public_id == public_id))
        price = next(x for x in p.prices if x.currency == "KES")
        price.amount_minor = 330000
        db.session.commit()
    res = admin.post(
        f"{MIGRATION}/apply",
        {"rows": rows, "preview_token": preview["preview_token"], "confirm": True},
    )
    assert res.status_code == 400 and "Preview again" in str(res.get_json())
    preview = admin.post(f"{MIGRATION}/preview", {"rows": rows}).get_json()["data"]
    res = admin.post(
        f"{MIGRATION}/apply",
        {"rows": rows, "preview_token": preview["preview_token"], "confirm": True},
    )
    assert res.status_code == 200, res.get_json()
    with app.app_context():
        p = db.session.scalar(select(Product).where(Product.public_id == public_id))
        usd = db.session.scalar(
            select(ProductPrice).where(
                ProductPrice.product_id == p.id, ProductPrice.currency == "USD"
            )
        )
        assert usd.amount_minor == 2499 and usd.is_active
        kes = next(x for x in p.prices if x.currency == "KES")
        assert kes.is_active  # kept unless the admin chooses to deactivate it
        order = db.session.get(Order, order_id) if isinstance(order_id, int) else None
        order = order or db.session.scalar(select(Order).where(Order.public_id == order_id))
        assert (order.currency, order.total_minor) == ("KES", 325000)  # history untouched
        assert db.session.scalar(
            select(AuditLog).where(AuditLog.action == "commerce.currency_migration")
        )


def test_currency_migration_can_deactivate_the_kes_price(ushop):
    admin, app = ushop["admin"], ushop["app"]
    product = _kes_only(admin, "Steady Steps Planner", kes=260000)
    public_id = _public_id(app, product["id"])
    rows = [{"kind": "product", "id": public_id, "amount": "19.99"}]
    body = {"rows": rows, "deactivate_source": True}
    preview = admin.post(f"{MIGRATION}/preview", body).get_json()["data"]
    res = admin.post(
        f"{MIGRATION}/apply", body | {"preview_token": preview["preview_token"], "confirm": True}
    )
    assert res.status_code == 200, res.get_json()
    with app.app_context():
        p = db.session.scalar(select(Product).where(Product.public_id == public_id))
        by = {(x.currency, x.kind): x for x in p.prices}
        assert by[("USD", "regular")].amount_minor == 1999
        assert by[("KES", "regular")].is_active is False
        assert by[("KES", "regular")].amount_minor == 260000  # kept for the record


def test_currency_migration_validates_and_respects_permissions(ushop, as_role):
    admin, app = ushop["admin"], ushop["app"]
    product = _kes_only(admin, "Gentle Reset Toolkit")
    public_id = _public_id(app, product["id"])
    bad = admin.post(
        f"{MIGRATION}/preview", {"rows": [{"kind": "product", "id": public_id, "amount": "-3"}]}
    )
    assert bad.status_code == 400
    tiny = admin.post(
        f"{MIGRATION}/preview", {"rows": [{"kind": "product", "id": public_id, "amount": "1.50"}]}
    ).get_json()["data"]
    assert "minimum" in tiny["rows"][0]["warning"]
    support = as_role("customer_support", email="support@example.org")
    res = support.post(
        f"{MIGRATION}/preview", {"rows": [{"kind": "product", "id": public_id, "amount": "9.99"}]}
    )
    assert res.status_code in (400, 403)
    assert support.post(f"{MIGRATION}/apply", {"rows": [], "confirm": True}).status_code in (
        400,
        403,
    )
