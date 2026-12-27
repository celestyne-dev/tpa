"""Commerce Studio 2027: server-side promotions (codes, automatic discounts, limits)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.extensions import db
from app.models import Order, Promotion, PromotionRedemption, Receipt
from app.services.mail import MemoryBackend

from .conftest import register_customer
from .test_commerce_catalogue import _sellable
from .test_commerce_checkout import _key, _public_id, _send_webhook, shop  # noqa: F401

PROMOS = "/api/v1/admin/promotions"
QUOTE = "/api/v1/cart/quote"


@pytest.fixture()
def pshop(shop):  # noqa: F811
    MemoryBackend.outbox.clear()
    return shop


def _promo(admin, **values):
    body = {"name": "Welcome", "code": "WELCOME10", "kind": "percentage", "percent": "10"}
    body.update(values)
    body.setdefault("status", "active")
    res = admin.post(PROMOS, body)
    assert res.status_code == 201, res.get_json()
    return res.get_json()["data"]


def _quote(shopper, ids, code=None, currency="USD"):
    body = {"items": [{"product_id": i} for i in ids], "currency": currency}
    if code is not None:
        body["promotion_code"] = code
    return shopper.post(QUOTE, body).get_json()["data"]


def _buy(shopper, ids, code=None, expected=None, currency="USD", key=None):
    q = _quote(shopper, ids, code, currency)
    body = {
        "items": [{"product_id": i} for i in ids],
        "currency": currency,
        "expected_total_minor": q["total"]["amount_minor"] if expected is None else expected,
        "idempotency_key": key or _key(),
        "accept_terms": True,
        "age_confirmed": True,
    }
    if code is not None:
        body["promotion_code"] = code
    return shopper.post("/api/v1/checkout", body)


def _pay(store, client, order):
    ref = order["payment"]["reference"]
    store["paystack"].pay(ref)
    res = _send_webhook(
        client, store["paystack"], "charge.success", store["paystack"].transactions[ref]
    )
    assert res.status_code == 200, res.get_json()


def test_percentage_code_is_applied_on_the_server_and_charged(pshop, client):
    _promo(pshop["admin"])
    q = _quote(pshop["shopper"], [pshop["public_id"]], " welcome10 ")
    assert q["promotion"]["code"] == "WELCOME10" and q["promotion_error"] is None
    assert (q["subtotal"]["amount_minor"], q["discount"]["amount_minor"]) == (1500, 150)
    assert q["total"]["amount_minor"] == 1350
    res = _buy(pshop["shopper"], [pshop["public_id"]], "WELCOME10")
    assert res.status_code == 201, res.get_json()
    order = res.get_json()["data"]["order"]
    assert order["discount"]["amount_minor"] == 150 and order["promotion_code"] == "WELCOME10"
    tx = pshop["paystack"].transactions[order["payment"]["reference"]]
    assert tx["amount"] == 1350  # Paystack is asked for the discounted, server-computed total
    _pay(pshop, client, order)
    with pshop["app"].app_context():
        row = db.session.scalar(select(PromotionRedemption))
        assert row.status == "redeemed" and row.discount_minor == 150
        o = db.session.scalar(select(Order).where(Order.public_id == order["id"]))
        assert o.items[0].unit_amount_minor == 1500 and o.items[0].line_total_minor == 1350
        receipt = db.session.scalar(select(Receipt).where(Receipt.order_id == o.id))
        assert receipt.data["discount_minor"] == 150
        assert receipt.data["promotion_code"] == "WELCOME10"
    bodies = "\n".join(m.text for m in MemoryBackend.outbox)
    assert "Discount (WELCOME10): -USD 1.50" in bodies


def test_tampered_totals_and_invalid_codes_are_refused(pshop):
    _promo(pshop["admin"])
    ids = [pshop["public_id"]]
    # The browser cannot claim the discounted total without the code (or invent one).
    assert _buy(pshop["shopper"], ids, expected=1350).status_code == 409
    q = _quote(pshop["shopper"], ids, "NOPE")
    assert q["promotion"] is None and q["promotion_error"] == "This code isn't valid."
    assert q["total"]["amount_minor"] == 1500
    res = _buy(pshop["shopper"], ids, "NOPE", expected=1500)
    assert res.status_code == 409 and "isn't valid" in str(res.get_json())


def test_expired_paused_and_future_codes(pshop):
    admin, ids = pshop["admin"], [pshop["public_id"]]
    now = datetime.now(UTC)
    _promo(admin, code="OLD", ends_at=(now - timedelta(days=1)).isoformat())
    assert _quote(pshop["shopper"], ids, "OLD")["promotion_error"] == "This code has expired."
    _promo(admin, code="SOON", starts_at=(now + timedelta(days=2)).isoformat())
    assert _quote(pshop["shopper"], ids, "SOON")["promotion_error"] == "This code isn't valid."
    _promo(admin, code="PAUSED", status="paused")
    assert _quote(pshop["shopper"], ids, "PAUSED")["promotion_error"] == "This code isn't valid."


def test_global_limit_and_release_when_an_order_is_cancelled(pshop):
    admin, ids = pshop["admin"], [pshop["public_id"]]
    promo = _promo(admin, code="ONCE", max_redemptions=1)
    res = _buy(pshop["shopper"], ids, "ONCE")
    assert res.status_code == 201, res.get_json()
    order = res.get_json()["data"]["order"]
    other = register_customer(pshop["app"], email="second@example.com")
    q = _quote(other, ids, "ONCE")
    assert q["promotion_error"] == "This code has reached its usage limit."
    assert admin.get(f"{PROMOS}/{promo['id']}").get_json()["data"]["redemption_count"] == 1
    # Cancelling the unpaid order gives the use back.
    res = pshop["shopper"].post(f"/api/v1/checkout/orders/{order['id']}/cancel")
    assert res.status_code == 200, res.get_json()
    assert admin.get(f"{PROMOS}/{promo['id']}").get_json()["data"]["redemption_count"] == 0
    assert _buy(other, ids, "ONCE").status_code == 201


def test_per_customer_limit_and_first_purchase_only(pshop, client):
    admin, ids = pshop["admin"], [pshop["public_id"]]
    _promo(admin, code="FIRST", first_purchase_only=True, max_per_customer=1)
    res = _buy(pshop["shopper"], ids, "FIRST")
    assert res.status_code == 201, res.get_json()
    _pay(pshop, client, res.get_json()["data"]["order"])
    with pshop["app"].app_context():
        second = _sellable_id(pshop)
    q = _quote(pshop["shopper"], [second], "FIRST")
    assert q["promotion_error"] in (
        "You've already used this code.",
        "This code is for a first purchase only.",
    )


def _sellable_id(pshop):
    product = _sellable(pshop["admin"], "Second Workbook", price=900)
    return _public_id(pshop["app"], product["id"])


def test_minimum_subtotal_fixed_currency_and_provider_minimum(pshop):
    admin, ids = pshop["admin"], [pshop["public_id"]]
    _promo(admin, code="BIG", kind="fixed", amount="5.00", currency="USD", min_subtotal="50.00")
    assert "at least USD 50.00" in _quote(pshop["shopper"], ids, "BIG")["promotion_error"]
    _promo(admin, code="KESOFF", kind="fixed", amount="100.00", currency="KES")
    q = _quote(pshop["shopper"], ids, "KESOFF")
    assert q["promotion_error"] == "This code can't be used for payments in USD."
    _promo(admin, code="ALMOSTFREE", kind="fixed", amount="14.00", currency="USD")
    q = _quote(pshop["shopper"], ids, "ALMOSTFREE")
    assert q["promotion_error"] == "This code can't be used for an order this small."
    _promo(admin, code="FIVE", kind="fixed", amount="5.00", currency="USD")
    q = _quote(pshop["shopper"], ids, "FIVE")
    assert q["total"]["amount_minor"] == 1000 and q["total"]["amount_minor"] >= 0


def test_product_scope_and_best_automatic_discount(pshop):
    admin = pshop["admin"]
    second = _sellable_id(pshop)
    _promo(admin, name="Auto small", code="", automatic=True, percent="5")
    _promo(
        admin,
        name="Auto big",
        code="",
        automatic=True,
        percent="20",
        scope="products",
        scope_values=[second],
    )
    q = _quote(pshop["shopper"], [pshop["public_id"], second])
    # 5% of 2400 = 120 versus 20% of 900 = 180: the larger automatic discount wins.
    assert q["promotion"]["label"] == "Auto big" and q["discount"]["amount_minor"] == 180
    line = next(x for x in q["lines"] if x["product_id"] == second)
    assert line["discount"]["amount_minor"] == 180
    # An entered code replaces automatic promotions (one promotion per order).
    _promo(admin, code="TEN", percent="10")
    q = _quote(pshop["shopper"], [pshop["public_id"], second], "TEN")
    assert q["promotion"]["code"] == "TEN" and q["discount"]["amount_minor"] == 240


def test_admin_rules_permissions_and_report(pshop, as_role, client):
    admin = pshop["admin"]
    bad = admin.post(PROMOS, {"name": "X", "kind": "percentage", "percent": "150", "code": "BAD"})
    assert bad.status_code == 400
    assert (
        admin.post(PROMOS, {"name": "No code", "kind": "percentage", "percent": "5"}).status_code
        == 400
    )
    promo = _promo(admin, code="SPRING")
    assert (
        admin.post(
            PROMOS, {"name": "Dup", "code": "spring", "kind": "percentage", "percent": "5"}
        ).status_code
        == 400
    )
    support = as_role("customer_support", email="support@example.org")
    assert (
        support.post(
            PROMOS, {"name": "S", "code": "SUPPORT", "kind": "percentage", "percent": "5"}
        ).status_code
        == 403
    )
    res = _buy(pshop["shopper"], [pshop["public_id"]], "SPRING")
    _pay(pshop, client, res.get_json()["data"]["order"])
    # A used promotion keeps its value: pause and duplicate instead.
    res = admin.patch(
        f"{PROMOS}/{promo['id']}", {"percent": "50", "lock_version": promo["lock_version"]}
    )
    assert res.status_code == 409
    res = admin.patch(
        f"{PROMOS}/{promo['id']}", {"status": "paused", "lock_version": promo["lock_version"]}
    )
    assert res.status_code == 200, res.get_json()
    copy = admin.post(f"{PROMOS}/{promo['id']}/duplicate").get_json()["data"]
    assert (
        copy["code"] == "SPRING-2" and copy["status"] == "draft" and copy["redemption_count"] == 0
    )
    report = admin.get(f"{PROMOS}/report?mode=test").get_json()["data"]
    row = next(r for r in report if r["code"] == "SPRING")
    assert (
        row["orders"] == 1 and row["discount"]["amount_minor"] == 150 and row["currency"] == "USD"
    )
    assert admin.get(f"{PROMOS}/report").get_json()["data"] == []  # live and test kept apart


def test_expired_orders_release_their_promotion(pshop):
    from app.services.commerce.payments import expire_orders

    promo = _promo(pshop["admin"], code="EXPIRE", max_redemptions=1)
    res = _buy(pshop["shopper"], [pshop["public_id"]], "EXPIRE")
    assert res.status_code == 201
    with pshop["app"].app_context():
        assert expire_orders(datetime.now(UTC) + timedelta(days=1)) == 1
        db.session.commit()
        p = db.session.scalar(select(Promotion).where(Promotion.public_id == promo["id"]))
        assert p.redemption_count == 0
        assert db.session.scalar(select(PromotionRedemption)).status == "released"
