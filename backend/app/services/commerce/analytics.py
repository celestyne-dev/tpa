"""Commerce Studio funnel: checkout, payment and customer figures, from verified records only.

Complements the existing commerce analytics report (``services/analytics/commerce.py``:
gross, refunds, net, sales by product, type and category over time), which is not
duplicated here.

Definitions (also shown to admins):

- **Checkout started:** an order was created (the shopper pressed Pay). Carts live in the
  browser and are not recorded, so cart activity is not reported (privacy by design).
- **Payment attempts:** payment attempts sent to Paystack; *failed* = declined or errored;
  *abandoned* = Paystack reported the shopper left.
- **Successful purchase:** an order whose payment the server verified (paid, or later
  refunded in part or full).
- **Abandoned checkout:** an order that expired or was cancelled without being paid. Only
  counted; no email is sent.
- **Conversion:** successful purchases ÷ checkouts started, in the period.
- **Gross:** amounts charged on verified payments (already after discounts). **Net** = gross −
  refunds. **Average order value** = gross ÷ successful purchases.
- **New customer:** their first verified purchase is in the period; **returning**: they had one
  before the period.

Everything is per currency (KES and USD are never added together) and per mode (test and live
are never mixed). Pending and failed payments are never revenue.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from sqlalchemy import func, select

from ...commerce.currency import money
from ...extensions import db
from ...models import (
    Order,
    OrderItem,
    PaymentAttempt,
    PaymentTransaction,
    Product,
)
from ...utils.errors import ValidationError

PAID = ("paid", "partially_refunded", "refunded")


def _bucket() -> dict[str, Any]:
    return {
        "gross_minor": 0,
        "refunds_minor": 0,
        "discounts_minor": 0,
        "purchases": 0,
        "subscription_minor": 0,
    }


def summary(args: dict[str, Any]) -> dict[str, Any]:
    from .order_admin import _parse_date

    mode = args.get("mode") or "live"
    if mode not in ("live", "test"):
        raise ValidationError(details={"mode": ["Use live or test."]})
    start = _parse_date(args.get("date_from"))
    end = _parse_date(args.get("date_to"), end=True)

    def window(column):
        conds = []
        if start:
            conds.append(column >= start)
        if end:
            conds.append(column < end)
        return conds

    # ---- funnel --------------------------------------------------------------------------
    started = (
        db.session.scalar(
            select(func.count(Order.id)).where(Order.mode == mode, *window(Order.created_at))
        )
        or 0
    )
    attempts = dict(
        db.session.execute(
            select(PaymentAttempt.status, func.count(PaymentAttempt.id))
            .join(Order, Order.id == PaymentAttempt.order_id)
            .where(Order.mode == mode, *window(PaymentAttempt.created_at))
            .group_by(PaymentAttempt.status)
        ).all()
    )
    abandoned = (
        db.session.scalar(
            select(func.count(Order.id)).where(
                Order.mode == mode,
                Order.status == "cancelled",
                Order.paid_at.is_(None),
                *window(Order.created_at),
            )
        )
        or 0
    )
    started_paid = (
        db.session.scalar(
            select(func.count(Order.id)).where(
                Order.mode == mode, Order.status.in_(PAID), *window(Order.created_at)
            )
        )
        or 0
    )

    # ---- money per currency --------------------------------------------------------------
    currencies: dict[str, dict[str, Any]] = defaultdict(_bucket)
    for currency, kind, count, total, discount in db.session.execute(
        select(
            Order.currency,
            Order.kind,
            func.count(Order.id),
            func.coalesce(func.sum(Order.total_minor), 0),
            func.coalesce(func.sum(Order.discount_minor), 0),
        )
        .where(Order.mode == mode, Order.status.in_(PAID), *window(Order.paid_at))
        .group_by(Order.currency, Order.kind)
    ):
        b = currencies[currency]
        b["gross_minor"] += int(total)
        b["discounts_minor"] += int(discount)
        b["purchases"] += int(count)
        if kind == "subscription":
            b["subscription_minor"] += int(total)
    # Refunds as recorded transactions (the same source as the revenue report).
    for currency, total in db.session.execute(
        select(
            PaymentTransaction.currency,
            func.coalesce(func.sum(PaymentTransaction.amount_minor), 0),
        )
        .where(
            PaymentTransaction.kind == "refund",
            PaymentTransaction.mode == mode,
            *window(PaymentTransaction.created_at),
        )
        .group_by(PaymentTransaction.currency)
    ):
        currencies[currency]["refunds_minor"] += int(total)

    # ---- customers ----------------------------------------------------------------------
    first_paid = (
        select(Order.customer_id, func.min(Order.paid_at).label("first"))
        .where(Order.mode == mode, Order.status.in_(PAID))
        .group_by(Order.customer_id)
        .subquery()
    )
    buyers = (
        select(Order.customer_id)
        .where(Order.mode == mode, Order.status.in_(PAID), *window(Order.paid_at))
        .distinct()
        .subquery()
    )
    new_customers = returning = 0
    for _cid, first in db.session.execute(
        select(first_paid.c.customer_id, first_paid.c.first).join(
            buyers, buyers.c.customer_id == first_paid.c.customer_id
        )
    ):
        if start is None or (first is not None and _aware(first) >= start):
            new_customers += 1
        else:
            returning += 1

    # ---- course sales (product lines of course products) ------------------------------
    course_rows = db.session.execute(
        select(
            OrderItem.currency,
            func.count(OrderItem.id),
            func.coalesce(func.sum(OrderItem.line_total_minor), 0),
        )
        .join(Order, Order.id == OrderItem.order_id)
        .join(Product, Product.id == OrderItem.product_id)
        .where(
            Order.mode == mode,
            Order.status.in_(PAID),
            Product.product_type == "course",
            *window(Order.paid_at),
        )
        .group_by(OrderItem.currency)
    ).all()
    courses = {c: (int(n), int(t)) for c, n, t in course_rows}

    out_currencies = []
    for code, b in sorted(currencies.items()):
        net = b["gross_minor"] - b["refunds_minor"]
        out_currencies.append(
            {
                "currency": code,
                "gross": money(b["gross_minor"], code),
                "refunds": money(b["refunds_minor"], code),
                "discounts": money(b["discounts_minor"], code),
                "net": money(net, code),
                "purchases": b["purchases"],
                "average_order_value": money(
                    b["gross_minor"] // b["purchases"] if b["purchases"] else 0, code
                ),
                "membership_revenue": money(b["subscription_minor"], code),
                "course_revenue": money(courses.get(code, (0, 0))[1], code),
                "courses_sold": courses.get(code, (0, 0))[0],
            }
        )
    failed = int(attempts.get("failed", 0)) + int(attempts.get("mismatch", 0))
    return {
        "mode": mode,
        "date_from": args.get("date_from"),
        "date_to": args.get("date_to"),
        "funnel": {
            "checkouts_started": int(started),
            "payment_attempts": int(sum(attempts.values())),
            "payments_failed": failed,
            "payments_abandoned": int(attempts.get("abandoned", 0)),
            "successful_purchases": int(started_paid),
            "abandoned_checkouts": int(abandoned),
            "conversion_percent": round(100 * started_paid / started, 1) if started else None,
            "cart_activity": None,  # carts are kept in the browser and not recorded
        },
        "customers": {"new": new_customers, "returning": returning},
        "currencies": out_currencies,
        "definitions": __doc__.split("Definitions (also shown to admins):", 1)[1]
        .split("Everything is per currency", 1)[0]
        .strip(),
    }


def _aware(value):
    from datetime import UTC

    return value if value.tzinfo else value.replace(tzinfo=UTC)
