"""Commerce Studio 2027, second part: product editorial sections, USD readiness and
analytics. Fictional data only; Paystack is the in-process fake (simulated, not real)."""

from __future__ import annotations

import pytest

from .test_commerce_catalogue import PRODUCTS, _create, _sellable
from .test_commerce_checkout import _key, _send_webhook, shop  # noqa: F401
from .test_editorial import _published

ANALYTICS = "/api/v1/admin/commerce/funnel"
MIGRATION = "/api/v1/admin/commerce/currency-migration"


@pytest.fixture()
def cshop(shop):  # noqa: F811
    return shop


def test_editorial_sections_reach_the_product_page_and_drafts_never_leak(cshop, as_role, client):
    admin, app = cshop["admin"], cshop["app"]
    editor = as_role("editor")
    article = _published(editor, app)
    product = _sellable(admin, "Steady Ground Workbook")
    pid = product["id"]
    res = admin.patch(
        f"{PRODUCTS}/{pid}",
        {
            "outcomes": ["A calmer morning routine", "A simple weekly review"],
            "contents": ["Introduction", "Week 1: Noticing", "Week 2: Choosing"],
            "related_article_slugs": [article["slug"], "not-a-real-article"],
            "edition": "2027 Edition",
        },
    )
    assert res.status_code == 200, res.get_json()
    bad = admin.patch(f"{PRODUCTS}/{pid}", {"related_article_slugs": ["Not A Slug!"]})
    assert bad.status_code == 400
    # The live page keeps the published version until the product is published again.
    live = client.get(f"/api/v1/shop/products/{product['slug']}").get_json()["data"]
    assert live["outcomes"] == [] and live["contents"] == []
    assert admin.post(f"{PRODUCTS}/{pid}/publish").status_code == 200
    live = client.get(f"/api/v1/shop/products/{product['slug']}").get_json()["data"]
    assert live["outcomes"] == ["A calmer morning routine", "A simple weekly review"]
    assert live["contents"][1] == "Week 1: Noticing"
    assert live["edition"] == "2027 Edition"
    # Only published articles appear, in the editor's order; unknown slugs are skipped.
    assert [a["slug"] for a in live["related_articles"]] == [article["slug"]]
    # The admin view and the export carry the fields too.
    detail = admin.get(f"{PRODUCTS}/{pid}").get_json()["data"]
    assert detail["contents"] == ["Introduction", "Week 1: Noticing", "Week 2: Choosing"]


def test_usd_readiness_lists_what_needs_a_price(cshop):
    admin = cshop["admin"]
    kes = _sellable(admin, "Quiet Hours Planner", currency="KES", price=180000)
    unpriced = _create(admin, "Gentle Start Journal", short_description="A journal.")
    view = admin.get(MIGRATION).get_json()["data"]
    ready = view["readiness"]
    assert ready["target"] == "USD" and ready["ready"] is False
    titles = {r["title"] for r in ready["unavailable_until_priced"]}
    assert "Quiet Hours Planner" in titles
    assert ready["published_products_missing"] >= 1
    rows = {r["title"]: r for r in view["products"]}
    # KES-priced and completely unpriced paid products are both in the bulk editor.
    assert rows["Quiet Hours Planner"]["source"]["amount_minor"] == 180000
    assert rows["Gentle Start Journal"]["source"] is None
    # Prices can be set for an unpriced product through the same preview and confirmation.
    body = {"rows": [{"kind": "product", "id": unpriced["public_id"], "amount": "9.99"}]}
    preview = admin.post(f"{MIGRATION}/preview", body).get_json()["data"]
    assert preview["rows"][0]["source"] is None
    res = admin.post(
        f"{MIGRATION}/apply", body | {"preview_token": preview["preview_token"], "confirm": True}
    )
    assert res.status_code == 200, res.get_json()
    view = admin.get(MIGRATION).get_json()["data"]
    assert "Gentle Start Journal" not in {r["title"] for r in view["products"]}
    assert kes["slug"]


def _buy(shopper, product_id, currency="USD", total=1500):
    return shopper.post(
        "/api/v1/checkout",
        {
            "items": [{"product_id": product_id}],
            "currency": currency,
            "expected_total_minor": total,
            "idempotency_key": _key(),
            "accept_terms": True,
            "age_confirmed": True,
        },
    )


def test_analytics_funnel_and_sales_are_per_currency_and_mode(cshop, client):
    shopper, admin = cshop["shopper"], cshop["admin"]
    paid = _buy(shopper, cshop["public_id"]).get_json()["data"]["order"]
    ref = paid["payment"]["reference"]
    cshop["paystack"].pay(ref)
    _send_webhook(client, cshop["paystack"], "charge.success", cshop["paystack"].transactions[ref])
    other = _sellable(admin, "Bright Days Toolkit", price=900)
    abandoned = _buy(shopper, other["public_id"], total=900).get_json()["data"]["order"]
    assert shopper.post(f"/api/v1/checkout/orders/{abandoned['id']}/cancel").status_code == 200

    data = admin.get(f"{ANALYTICS}?mode=test").get_json()["data"]
    funnel = data["funnel"]
    assert funnel["checkouts_started"] == 2 and funnel["successful_purchases"] == 1
    assert funnel["abandoned_checkouts"] == 1 and funnel["conversion_percent"] == 50.0
    assert funnel["payment_attempts"] >= 2 and funnel["cart_activity"] is None
    usd = next(c for c in data["currencies"] if c["currency"] == "USD")
    assert usd["gross"]["amount_minor"] == 1500 and usd["purchases"] == 1
    assert usd["average_order_value"]["amount_minor"] == 1500
    assert usd["net"]["amount_minor"] == 1500
    assert data["customers"] == {"new": 1, "returning": 0}
    assert "Checkout started" in data["definitions"]
    # Live is kept apart from test.
    live = admin.get(f"{ANALYTICS}").get_json()["data"]
    assert live["funnel"]["checkouts_started"] == 0 and live["currencies"] == []
    assert admin.get(f"{ANALYTICS}?mode=other").status_code == 400


def test_analytics_needs_finance_permission(cshop, as_role):
    assert as_role("editor").get(ANALYTICS).status_code == 403


def test_transactional_emails_have_a_safe_branded_html_version(cshop, client):
    from app.services.commerce.email_html import to_html
    from app.services.mail import MemoryBackend

    out = to_html(
        "Your order <TPA-1>",
        "Hello <script>alert(1)</script>,\n\n- Calm Workbook: USD 15.00\n\n"
        "https://example.org/purchases?t=1&x=2\n\nThanks",
        "Think Positive Always",
    )
    assert "<script>" not in out and "&lt;script&gt;" in out
    assert "&lt;TPA-1&gt;" in out and "<li" in out
    assert 'href="https://example.org/purchases?t=1&amp;x=2"' in out and "Open link" in out
    assert "not a newsletter" in out and 'name="viewport"' in out
    MemoryBackend.outbox.clear()
    order = _buy(cshop["shopper"], cshop["public_id"]).get_json()["data"]["order"]
    ref = order["payment"]["reference"]
    cshop["paystack"].pay(ref)
    _send_webhook(client, cshop["paystack"], "charge.success", cshop["paystack"].transactions[ref])
    sent = [m for m in MemoryBackend.outbox if m.html]
    assert sent, "receipts carry an HTML alternative"
    assert all(m.text and "Think Positive Always" in m.html for m in sent)


def test_cart_quote_lines_carry_the_published_cover_or_none(cshop, client):
    res = cshop["shopper"].post(
        "/api/v1/cart/quote", {"items": [cshop["public_id"], "a" * 16], "currency": "USD"}
    )
    assert res.status_code == 200, res.get_json()
    lines = res.get_json()["data"]["lines"]
    assert "cover" in lines[0] and lines[1]["cover"] is None


def test_a_bundle_cannot_be_sold_while_an_included_product_is_a_draft(cshop):
    from .test_commerce_catalogue import PRODUCTS

    admin = cshop["admin"]
    draft = _create(admin, "Draft Journal", short_description="Not ready.")
    bundle = _create(admin, "Mixed Bundle", "bundle", short_description="Two titles.")
    res = admin.put(
        f"{PRODUCTS}/{bundle['id']}/bundle-items",
        {"product_ids": [cshop["product"]["id"], draft["id"]]},
    )
    assert res.status_code == 200, res.get_json()
    admin.post(f"{PRODUCTS}/{bundle['id']}/prices", {"currency": "USD", "amount_minor": 2000})
    detail = admin.get(f"{PRODUCTS}/{bundle['id']}").get_json()["data"]
    problems = " ".join(detail["issues"] + detail["blockers"])
    assert "Draft Journal" in problems and "not published yet" in problems
