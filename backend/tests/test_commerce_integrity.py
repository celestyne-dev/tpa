"""Commerce Studio 2027, pre-merge integrity checks: one test per critical scenario.

All payments use the simulated Paystack (``FakePaystack``); no real request is made.
"""

# ruff: noqa: F811  (pytest fixtures imported from other test modules)

from __future__ import annotations

from sqlalchemy import func, select

from app.extensions import db
from app.models import Entitlement, Order, PaymentTransaction, SiteSetting

from .conftest import register_customer
from .test_commerce_catalogue import PRODUCTS, _create, _sellable
from .test_commerce_checkout import (
    _checkout,
    _key,
    _order_db_id,
    _paid_order,
    _public_id,
    _send_webhook,
    shop,  # noqa: F401
)
from .test_membership_checkout import _join, club  # noqa: F401

QUOTE = "/api/v1/cart/quote"


def _quote(shopper, ids, currency):
    res = shopper.post(QUOTE, {"items": [{"product_id": i} for i in ids], "currency": currency})
    assert res.status_code == 200, res.get_json()
    return res.get_json()["data"]


def _count(app, model, *where):
    with app.app_context():
        return db.session.scalar(select(func.count()).select_from(model).where(*where))


def _pay(shop, client, order, **kw):
    ref = order["payment"]["reference"]
    shop["paystack"].pay(ref, **kw)
    return _send_webhook(
        client, shop["paystack"], "charge.success", shop["paystack"].transactions[ref]
    )


# 1 -------------------------------------------------------------------------------------------
def test_a_usd_only_product_never_starts_a_kes_payment(shop, client):
    usd_only = _sellable(shop["admin"], "Dollar Journal", price=900)
    pid = _public_id(shop["app"], usd_only["id"])
    quote = _quote(shop["shopper"], [pid], "KES")
    assert quote["can_checkout"] is False and quote["lines"][0]["problem"] == "Not sold in KES."
    before = len(shop["paystack"].transactions)
    res = _checkout(shop["shopper"], [pid], currency="KES", expected=90000)
    assert res.status_code in (400, 409), res.get_json()
    assert len(shop["paystack"].transactions) == before  # Paystack was never asked
    # The USD order asks Paystack for exactly its own amount and currency.
    order = _checkout(shop["shopper"], [pid]).get_json()["data"]["order"]
    tx = shop["paystack"].transactions[order["payment"]["reference"]]
    assert (tx["currency"], tx["amount"]) == ("USD", 900)
    # A KES (or wrong-amount) payment for that USD order is never accepted.
    assert _pay(shop, client, order, currency="KES", amount=90000).status_code == 200
    with shop["app"].app_context():
        row = db.session.scalar(select(Order).where(Order.public_id == order["id"]))
        assert row.status != "paid" and row.paid_at is None
    assert _count(shop["app"], Entitlement, Entitlement.order_id == row.id) == 0


# 2 -------------------------------------------------------------------------------------------
def test_a_product_without_a_usd_price_cannot_be_bought_in_usd(shop):
    kes_only = _sellable(shop["admin"], "Shilling Guide", price=120000, currency="KES")
    pid = _public_id(shop["app"], kes_only["id"])
    quote = _quote(shop["shopper"], [pid], "USD")
    assert quote["can_checkout"] is False and quote["lines"][0]["problem"] == "Not sold in USD."
    before = _count(shop["app"], Order)
    assert _checkout(shop["shopper"], [pid], expected=0).status_code in (400, 409)
    assert _count(shop["app"], Order) == before


# 3 -------------------------------------------------------------------------------------------
def test_historical_kes_orders_receipts_and_refunds_never_change(shop, client, as_role):
    res = _checkout(shop["shopper"], [shop["public_id"]], currency="KES")
    order = res.get_json()["data"]["order"]
    assert _pay(shop, client, order).status_code == 200
    oid = _order_db_id(shop["app"], order["id"])
    manager = as_role("orders_manager")
    refund = manager.post(
        f"/api/v1/admin/orders/{oid}/refunds",
        {"reason": "Partial", "amount_minor": 50000, "idempotency_key": _key()},
    )
    assert refund.status_code == 201, refund.get_json()

    def snapshot():
        detail = manager.get(f"/api/v1/admin/orders/{oid}").get_json()["data"]
        with shop["app"].app_context():
            txs = sorted(
                (t.kind, t.amount_minor, t.currency)
                for t in db.session.scalars(
                    select(PaymentTransaction).where(PaymentTransaction.order_id == oid)
                )
            )
        return detail["currency"], detail["total"], detail.get("receipt"), detail["refunds"], txs

    before = snapshot()
    assert before[0] == "KES" and before[1]["amount_minor"] == 195000
    # The product moves to USD-only: typed USD price, KES price deactivated.
    admin = shop["admin"]
    preview = admin.post(
        "/api/v1/admin/commerce/currency-migration/preview",
        {
            "source": "KES",
            "target": "USD",
            "rows": [{"kind": "product", "id": shop["public_id"], "amount": "16.00"}],
            "deactivate_source": True,
        },
    )
    assert preview.status_code == 200, preview.get_json()
    applied = admin.post(
        "/api/v1/admin/commerce/currency-migration/apply",
        {
            "source": "KES",
            "target": "USD",
            "rows": [{"kind": "product", "id": shop["public_id"], "amount": "16.00"}],
            "deactivate_source": True,
            "preview_token": preview.get_json()["data"]["preview_token"],
            "confirm": True,
        },
    )
    assert applied.status_code == 200, applied.get_json()
    assert snapshot() == before
    library = shop["shopper"].get("/api/v1/account/library").get_json()["data"]
    assert library[0]["status"] == "active"  # access bought in KES is untouched


# 4 -------------------------------------------------------------------------------------------
def test_discounts_cannot_change_what_is_charged(shop, client):
    admin = shop["admin"]
    res = admin.post(
        "/api/v1/admin/promotions",
        {"name": "Ten", "code": "TEN", "kind": "percentage", "percent": "10", "status": "active"},
    )
    assert res.status_code == 201, res.get_json()
    quote = (
        shop["shopper"]
        .post(
            QUOTE,
            {
                "items": [{"product_id": shop["public_id"]}],
                "currency": "USD",
                "promotion_code": "TEN",
            },
        )
        .get_json()["data"]
    )
    assert quote["total"]["amount_minor"] == 1350
    # A browser claiming a bigger discount (or none) is refused; nothing is created.
    for wrong in (100, 1500):
        res = shop["shopper"].post(
            "/api/v1/checkout",
            {
                "items": [{"product_id": shop["public_id"]}],
                "currency": "USD",
                "promotion_code": "TEN",
                "expected_total_minor": wrong,
                "idempotency_key": _key(),
                "accept_terms": True,
                "age_confirmed": True,
            },
        )
        assert res.status_code in (400, 409), res.get_json()
    order = (
        shop["shopper"]
        .post(
            "/api/v1/checkout",
            {
                "items": [{"product_id": shop["public_id"]}],
                "currency": "USD",
                "promotion_code": "TEN",
                "expected_total_minor": 1350,
                "idempotency_key": _key(),
                "accept_terms": True,
                "age_confirmed": True,
            },
        )
        .get_json()["data"]["order"]
    )
    assert shop["paystack"].transactions[order["payment"]["reference"]]["amount"] == 1350
    # Paying less than the server total never fulfils the order.
    _pay(shop, client, order, amount=100)
    assert _count(shop["app"], Entitlement) == 0


# 5 -------------------------------------------------------------------------------------------
def test_repeated_webhooks_never_duplicate_access(shop, client):
    order = _paid_order(shop, client)
    tx = shop["paystack"].transactions[order["payment"]["reference"]]
    for _ in range(3):
        assert _send_webhook(client, shop["paystack"], "charge.success", tx).status_code == 200
    assert _count(shop["app"], Entitlement) == 1
    with shop["app"].app_context():
        assert (
            db.session.scalar(
                select(func.count())
                .select_from(PaymentTransaction)
                .where(PaymentTransaction.kind == "charge")
            )
            == 1
        )


# 6 -------------------------------------------------------------------------------------------
def test_refunding_a_bundle_keeps_a_separately_bought_product(shop, client, as_role):
    admin, app = shop["admin"], shop["app"]
    second = _sellable(admin, "Evening Journal", price=900)
    bundle = _create(admin, "Starter Bundle", "bundle", short_description="Both titles.")
    admin.put(
        f"{PRODUCTS}/{bundle['id']}/bundle-items",
        {"product_ids": [shop["product"]["id"], second["id"]]},
    )
    admin.post(f"{PRODUCTS}/{bundle['id']}/prices", {"currency": "USD", "amount_minor": 2000})
    admin.patch(f"{PRODUCTS}/{bundle['id']}", {"sales_status": "on_sale"})
    assert admin.post(f"{PRODUCTS}/{bundle['id']}/publish").status_code == 200
    # The customer first buys the workbook on its own, then the bundle that contains it.
    _paid_order(shop, client)
    bundle_order = _checkout(shop["shopper"], [_public_id(app, bundle["id"])])
    assert bundle_order.status_code == 201, bundle_order.get_json()
    bundle_order = bundle_order.get_json()["data"]["order"]
    assert _pay(shop, client, bundle_order).status_code == 200

    with app.app_context():
        db.session.add(SiteSetting(key="payments.refunds_via_provider", value=True))
        db.session.commit()
    oid = _order_db_id(app, bundle_order["id"])
    manager = as_role("orders_manager")
    refund = manager.post(
        f"/api/v1/admin/orders/{oid}/refunds",
        {"reason": "Bundle refund", "idempotency_key": _key()},
    ).get_json()["data"]["refund"]
    assert refund["revoke_access"] is True
    data = {
        "id": int(refund["provider_refund_id"]),
        "status": "processed",
        "transaction_reference": bundle_order["payment"]["reference"],
        "amount": 2000,
        "currency": "USD",
        "domain": "test",
    }
    assert _send_webhook(client, shop["paystack"], "refund.processed", data).status_code == 200

    with app.app_context():
        rows = {
            (e.source, e.product.title): e.status for e in db.session.scalars(select(Entitlement))
        }
    assert rows[("purchase", "Calm Mornings Workbook")] == "active"  # bought separately
    assert rows[("purchase", "Starter Bundle")] == "revoked"
    assert rows[("bundle", "Evening Journal")] == "revoked"
    assert rows[("bundle", "Calm Mornings Workbook")] == "revoked"
    library = shop["shopper"].get("/api/v1/account/library").get_json()["data"]
    workbook = [i for i in library if i["product"]["title"] == "Calm Mornings Workbook"]
    assert any(i["status"] == "active" and i["files"] for i in workbook)


# 7 -------------------------------------------------------------------------------------------
def test_test_payments_never_appear_as_live_revenue(shop, client):
    _paid_order(shop, client)
    admin = shop["admin"]
    live = admin.get("/api/v1/admin/reports/revenue?mode=live").get_json()["data"]
    assert not live["currencies"]
    test = admin.get("/api/v1/admin/reports/revenue?mode=test").get_json()["data"]
    assert test["currencies"]
    funnel = admin.get("/api/v1/admin/commerce/funnel?mode=live").get_json()["data"]
    assert funnel["funnel"]["successful_purchases"] == 0 and funnel["currencies"] == []


# 8 -------------------------------------------------------------------------------------------
def test_test_mode_never_sells_to_real_customers_in_production(club, client):  # noqa: F811
    """Production keeps test checkout to accounts staff marked as test accounts: an ordinary
    customer or a guest cannot buy a product or start a membership, even if the
    "public test checkout" flag were set."""
    app = club["app"]
    app.config["ENV_NAME"] = "production"
    app.config["PAYMENTS_TEST_CHECKOUT_PUBLIC"] = True
    real = register_customer(app, "real.person@example.com", test_account=False)
    assert _join(club, shopper=real).status_code in (403, 409)
    product = _sellable(club["admin"], "Real Shop Item", price=500)
    pid = _public_id(app, product["id"])
    assert _checkout(real, [pid]).status_code in (403, 409)
    guest = client.post(
        "/api/v1/checkout/guest",
        json={
            "email": "guest@example.com",
            "items": [{"product_id": pid}],
            "currency": "USD",
            "expected_total_minor": 500,
            "idempotency_key": _key(),
            "accept_terms": True,
            "age_confirmed": True,
        },
    )
    assert guest.status_code in (403, 404, 409)
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(Entitlement)) == 0


# 9 -------------------------------------------------------------------------------------------
def test_private_files_stay_private(shop, client):
    _paid_order(shop, client)
    item = shop["shopper"].get("/api/v1/account/library").get_json()["data"][0]
    file = item["files"][0]
    url = f"/api/v1/account/library/{item['id']}/downloads"
    body = {"version_id": file["versions"][0]["version_id"]}
    assert client.post(url, json=body).status_code in (401, 403)  # anonymous
    stranger = register_customer(shop["app"], "stranger@example.com")
    assert stranger.post(url, body).status_code in (403, 404)
    ok = shop["shopper"].post(url, body)
    assert ok.status_code == 200 and ok.get_json()["data"]["url"].startswith("/api/v1/downloads/")
    # The short-lived link itself is tied to the buyer's session.
    assert client.get(ok.get_json()["data"]["url"]).status_code in (401, 403, 404)


# 10 ------------------------------------------------------------------------------------------
def test_membership_ending_never_revokes_a_separate_purchase(shop, client):
    from app.models import Customer, Product
    from app.services.commerce import access

    _paid_order(shop, client)
    with shop["app"].app_context():
        customer = db.session.scalar(select(Customer).where(Customer.email == "reader@example.com"))
        product = db.session.get(Product, shop["product"]["id"])
        product.membership_eligible = True
        access.grant(
            customer, product, source="membership", reference="subscription-1", reason="Member"
        )
        db.session.commit()
        assert access.revoke("membership", "subscription-1", "Membership ended") == 1
        db.session.commit()
        rows = {e.source: e.status for e in db.session.scalars(select(Entitlement))}
    assert rows == {"purchase": "active", "membership": "revoked"}
