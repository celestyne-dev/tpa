"""Currency migration (Commerce Studio › Currency): set USD prices for products and
membership plans that are priced in KES, deliberately and with a preview.

Rules (USD-first, 2027):

- Nothing is ever converted automatically. An administrator types each USD price. An
  optional rate (e.g. "129.50" KES per USD) only *suggests* a figure in the preview.
- ``preview`` validates every row and returns a ``preview_token`` (a hash of the planned
  changes and the current prices). ``apply`` refuses a stale token, so prices that changed
  after the preview are never overwritten blindly; it also needs ``confirm: true``.
- Changes go through the normal editors: ``product_admin.set_price`` (regular price,
  revision, audit) and ``plans.add_price`` (a new immutable plan price; the old one is
  retired only for the same currency). The source (KES) price is kept unless the admin asks
  to deactivate it.
- Orders, payments, refunds, receipts and subscription records are never touched: they keep
  their own amount and currency. Open checkouts keep the price they were created with;
  the overview shows how many there are so the admin can decide when to switch.
"""

from __future__ import annotations

import hashlib
import json
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, select

from ...auth.permissions import Permission as P
from ...auth.rbac import effective_permissions
from ...commerce.currency import CURRENCIES, MAX_AMOUNT_MINOR, money, parse_major
from ...extensions import db
from ...models import (
    MembershipPlan,
    MembershipPlanPrice,
    Order,
    OrderItem,
    Product,
    ProductPrice,
    User,
)
from ...utils.errors import ForbiddenError, ValidationError
from .. import audit_service

OPEN_ORDER_STATUSES = ("pending", "awaiting_payment")
MAX_ROWS = 500
# Paystack's minimum transaction amount per currency (official docs), shown as a warning.
PROVIDER_MINIMUM_MINOR = {"USD": 200, "KES": 300}


def _can(actor: User, permission: P) -> bool:
    return permission.value in effective_permissions(actor)


def _rate(value: Any) -> Decimal | None:
    from ...cms.settings_registry import parse_exchange_rate

    if value in (None, ""):
        return None
    rate = parse_exchange_rate(value)
    if rate is None:
        raise ValidationError(details={"rate": ["Use a positive rate such as 129.50."]})
    return rate


def _suggest(amount_minor: int, rate: Decimal | None) -> dict | None:
    """source minor units / rate, rounded to the cent (both currencies have 2 digits)."""
    if rate is None:
        return None
    cents = int((Decimal(amount_minor) / rate).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return money(cents, "USD") if cents > 0 else None


def _open_orders_by_product(source: str) -> dict[int, int]:
    rows = db.session.execute(
        select(OrderItem.product_id, func.count(func.distinct(Order.id)))
        .join(Order, Order.id == OrderItem.order_id)
        .where(Order.status.in_(OPEN_ORDER_STATUSES), Order.currency == source)
        .group_by(OrderItem.product_id)
    )
    return {pid: n for pid, n in rows}


def overview(actor: User, source: str = "KES", target: str = "USD", rate: Any = None) -> dict:
    source, target = source.upper(), target.upper()
    if source not in CURRENCIES or target not in CURRENCIES or source == target:
        raise ValidationError(details={"currency": ["Choose two different currencies."]})
    rate = _rate(rate)
    products = []
    if _can(actor, P.PRODUCTS_VIEW):
        open_orders = _open_orders_by_product(source)
        rows = db.session.scalars(
            select(Product).where(Product.status != "archived").order_by(Product.title)
        )
        for product in rows:
            src = _regular(product, source)
            tgt = _regular(product, target)
            # Bulk editor: KES-priced items, and paid items with no price in the target
            # currency at all (so the whole USD catalogue can be prepared in one place).
            if src is None and (tgt is not None or product.pricing_model == "free"):
                continue
            products.append(
                {
                    "kind": "product",
                    "id": product.public_id,
                    "title": product.title,
                    "type": product.product_type,
                    "status": product.status,
                    "sales_status": product.sales_status,
                    "source": (money(src.amount_minor, source) | {"active": src.is_active})
                    if src
                    else None,
                    "target": money(tgt.amount_minor, target) | {"active": tgt.is_active}
                    if tgt
                    else None,
                    "suggested": _suggest(src.amount_minor, rate) if src else None,
                    "open_orders": open_orders.get(product.id, 0),
                }
            )
    plans = []
    if _can(actor, P.MEMBERSHIPS_VIEW):
        for plan in db.session.scalars(
            select(MembershipPlan)
            .where(MembershipPlan.status != "archived")
            .order_by(MembershipPlan.name)
        ):
            for price in plan.active_prices:
                if price.currency != source:
                    continue
                tgt = next(
                    (
                        p
                        for p in plan.active_prices
                        if p.interval == price.interval and p.currency == target
                    ),
                    None,
                )
                plans.append(
                    {
                        "kind": "plan_price",
                        "id": price.public_id,
                        "plan_id": plan.public_id,
                        "title": plan.name,
                        "interval": price.interval,
                        "status": plan.status,
                        "source": money(price.amount_minor, source),
                        "target": money(tgt.amount_minor, target) if tgt else None,
                        "suggested": _suggest(price.amount_minor, rate),
                    }
                )
    return {
        "source": source,
        "target": target,
        "readiness": readiness(target),
        "rate": format(rate, "f") if rate is not None else None,
        "products": products,
        "plans": plans,
        "missing_target": sum(1 for r in products + plans if r["target"] is None),
        "open_orders": sum(r.get("open_orders", 0) for r in products),
        "can_edit_products": _can(actor, P.PRODUCTS_MANAGE_PRICES),
        "can_edit_plans": _can(actor, P.MEMBERSHIPS_MANAGE),
        "notice": "Orders, receipts, refunds and subscription records keep their original "
        "amount and currency. Open checkouts keep the price they were created with.",
    }


def readiness(target: str = "USD") -> dict[str, Any]:
    """What still needs a price in the target currency before it can be sold in it.

    Published = visible in the shop. "Unavailable" = on sale today but with no active price in
    the target currency, so it shows "Price coming soon" until one is set. Nothing is
    converted or assigned here."""
    from ...models import Course

    def has(product: Product) -> bool:
        p = _regular(product, target)
        return p is not None and p.is_active

    published = list(
        db.session.scalars(
            select(Product).where(Product.status == "published", Product.pricing_model == "paid")
        )
    )
    missing = [p for p in published if not has(p)]
    unavailable = [p for p in missing if p.sales_status == "on_sale"]
    plans = list(
        db.session.scalars(select(MembershipPlan).where(MembershipPlan.status == "published"))
    )
    plans_missing = [
        plan for plan in plans if not any(pr.currency == target for pr in plan.active_prices)
    ]
    courses = list(
        db.session.scalars(
            select(Course).where(Course.status == "published", Course.access_type == "premium")
        )
    )
    courses_missing = [c for c in courses if c.product is None or not has(c.product)]
    return {
        "target": target,
        "published_products": len(published),
        "published_products_missing": len(missing),
        "unavailable_until_priced": [
            {"id": p.public_id, "title": p.title, "type": p.product_type} for p in unavailable
        ],
        "published_plans": len(plans),
        "published_plans_missing": [
            {"id": plan.public_id, "title": plan.name} for plan in plans_missing
        ],
        "paid_courses": len(courses),
        "paid_courses_missing": [
            {
                "id": c.public_id,
                "title": c.title,
                "product_id": c.product.public_id if c.product else None,
                "problem": "No product linked" if c.product is None else f"No {target} price",
            }
            for c in courses_missing
        ],
        "ready": not (missing or plans_missing or courses_missing),
    }


def _regular(product: Product, currency: str) -> ProductPrice | None:
    return next((p for p in product.prices if p.currency == currency and p.kind == "regular"), None)


def _plan(rows: Any, actor: User, source: str, target: str) -> list[dict[str, Any]]:
    """Validate the requested rows into a deterministic plan (no writes)."""
    if not isinstance(rows, list) or not rows:
        raise ValidationError(details={"rows": ["Add at least one price."]})
    if len(rows) > MAX_ROWS:
        raise ValidationError(details={"rows": [f"At most {MAX_ROWS} rows at a time."]})
    errors: dict[str, list[str]] = {}
    plan: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for i, row in enumerate(rows):
        key = f"rows.{i}"
        if not isinstance(row, dict) or row.get("kind") not in ("product", "plan_price"):
            errors[key] = ["Each row needs kind (product or plan_price), id and amount."]
            continue
        ident = str(row.get("id") or "")
        if (row["kind"], ident) in seen:
            errors[key] = ["This item appears twice."]
            continue
        seen.add((row["kind"], ident))
        try:
            amount = parse_major(str(row.get("amount", "")), target)
        except (ValueError, ArithmeticError):
            errors[key] = [f"Enter a {target} amount such as 19.99."]
            continue
        if not 0 < amount <= MAX_AMOUNT_MINOR:
            errors[key] = ["Enter an amount above zero."]
            continue
        warning = ""
        minimum = PROVIDER_MINIMUM_MINOR.get(target)
        if minimum and amount < minimum:
            warning = f"Below Paystack's minimum {money(minimum, target)['formatted']} per payment."
        if row["kind"] == "product":
            if not _can(actor, P.PRODUCTS_MANAGE_PRICES):
                errors[key] = ["You can't change product prices."]
                continue
            product = db.session.scalar(select(Product).where(Product.public_id == ident))
            src = _regular(product, source) if product else None
            if product is None:
                errors[key] = ["Product not found."]
                continue
            if product.pricing_model == "free":
                errors[key] = ["This product is free."]
                continue
            tgt = _regular(product, target)
            plan.append(
                {
                    "kind": "product",
                    "id": ident,
                    "title": product.title,
                    "source_minor": src.amount_minor if src else None,
                    "source_version": src.updated_at.isoformat() if src and src.updated_at else "",
                    "before_minor": tgt.amount_minor if tgt else None,
                    "before_version": tgt.updated_at.isoformat() if tgt and tgt.updated_at else "",
                    "amount_minor": amount,
                    "warning": warning,
                }
            )
        else:
            if not _can(actor, P.MEMBERSHIPS_MANAGE):
                errors[key] = ["You can't change membership prices."]
                continue
            price = db.session.scalar(
                select(MembershipPlanPrice).where(MembershipPlanPrice.public_id == ident)
            )
            if price is None or price.status != "active" or price.currency != source:
                errors[key] = [f"Active {source} plan price not found."]
                continue
            tgt = next(
                (
                    p
                    for p in price.plan.active_prices
                    if p.interval == price.interval and p.currency == target
                ),
                None,
            )
            if tgt is not None and tgt.amount_minor == amount:
                errors[key] = ["That is already the current price."]
                continue
            plan.append(
                {
                    "kind": "plan_price",
                    "id": ident,
                    "plan_id": price.plan.public_id,
                    "title": price.plan.name,
                    "interval": price.interval,
                    "source_minor": price.amount_minor,
                    "before_minor": tgt.amount_minor if tgt else None,
                    "before_id": tgt.public_id if tgt else None,
                    "lock_version": price.plan.lock_version,
                    "amount_minor": amount,
                    "warning": warning,
                }
            )
    if errors:
        raise ValidationError("Some prices need attention.", details=errors)
    return sorted(plan, key=lambda r: (r["kind"], r["id"]))


def _token(plan: list[dict[str, Any]], source: str, target: str, retire: bool) -> str:
    body = json.dumps(
        {"s": source, "t": target, "r": retire, "p": plan}, sort_keys=True, default=str
    )
    return hashlib.sha256(body.encode()).hexdigest()[:32]


def _rows_out(plan: list[dict[str, Any]], source: str, target: str) -> list[dict[str, Any]]:
    return [
        {
            "kind": r["kind"],
            "id": r["id"],
            "title": r["title"],
            "interval": r.get("interval"),
            "source": money(r["source_minor"], source) if r["source_minor"] is not None else None,
            "before": money(r["before_minor"], target) if r["before_minor"] is not None else None,
            "after": money(r["amount_minor"], target),
            "warning": r["warning"],
        }
        for r in plan
    ]


def preview(data: dict[str, Any], actor: User) -> dict[str, Any]:
    source = str(data.get("source") or "KES").upper()
    target = str(data.get("target") or "USD").upper()
    retire = bool(data.get("deactivate_source"))
    plan = _plan(data.get("rows"), actor, source, target)
    return {
        "source": source,
        "target": target,
        "deactivate_source": retire,
        "rows": _rows_out(plan, source, target),
        "preview_token": _token(plan, source, target, retire),
    }


def apply(data: dict[str, Any], actor: User) -> dict[str, Any]:
    from ..memberships import plans as plan_admin
    from . import product_admin

    if data.get("confirm") is not True:
        raise ValidationError(details={"confirm": ["Confirm the preview before applying it."]})
    source = str(data.get("source") or "KES").upper()
    target = str(data.get("target") or "USD").upper()
    retire = bool(data.get("deactivate_source"))
    plan = _plan(data.get("rows"), actor, source, target)
    if data.get("preview_token") != _token(plan, source, target, retire):
        raise ValidationError(
            "Prices changed since the preview. Preview again before applying.",
            details={"preview_token": ["Stale preview."]},
        )
    if not (_can(actor, P.PRODUCTS_MANAGE_PRICES) or _can(actor, P.MEMBERSHIPS_MANAGE)):
        raise ForbiddenError("You can't change prices.")
    applied = []
    for row in plan:
        if row["kind"] == "product":
            product = db.session.scalar(select(Product).where(Product.public_id == row["id"]))
            product_admin.set_price(
                product,
                {"currency": target, "kind": "regular", "amount_minor": row["amount_minor"]},
                actor,
            )
            if retire and _regular(product, source) is not None:
                promo = next(
                    (
                        p
                        for p in product.prices
                        if p.currency == source and p.kind == "promotional" and p.is_active
                    ),
                    None,
                )
                if promo is not None:
                    product_admin.set_price(
                        product,
                        {
                            "currency": source,
                            "kind": "promotional",
                            "amount_minor": promo.amount_minor,
                            "starts_at": promo.starts_at.isoformat() if promo.starts_at else None,
                            "ends_at": promo.ends_at.isoformat() if promo.ends_at else None,
                            "is_active": False,
                        },
                        actor,
                    )
                src = _regular(product, source)
                product_admin.set_price(
                    product,
                    {
                        "currency": source,
                        "kind": "regular",
                        "amount_minor": src.amount_minor,
                        "compare_at_minor": src.compare_at_minor,
                        "is_active": False,
                    },
                    actor,
                )
        else:
            price = db.session.scalar(
                select(MembershipPlanPrice).where(MembershipPlanPrice.public_id == row["id"])
            )
            plan_obj = price.plan
            plan_admin.add_price(
                plan_obj,
                {
                    "interval": row["interval"],
                    "amount_minor": row["amount_minor"],
                    "currency": target,
                    "lock_version": plan_obj.lock_version,
                },
                actor,
            )
            if retire:
                db.session.refresh(plan_obj)
                plan_admin.remove_price(
                    plan_obj, row["id"], {"lock_version": plan_obj.lock_version}, actor
                )
        applied.append(row["id"])
    audit_service.record(
        "commerce.currency_migration",
        "commerce",
        actor=actor,
        details={
            "source": source,
            "target": target,
            "deactivate_source": retire,
            "rows": [
                {
                    "kind": r["kind"],
                    "id": r["id"],
                    "before_minor": r["before_minor"],
                    "amount_minor": r["amount_minor"],
                    "source_minor": r["source_minor"],
                }
                for r in plan
            ],
        },
    )
    return {"applied": len(applied), "rows": _rows_out(plan, source, target)}
