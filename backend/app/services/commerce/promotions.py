"""Discounts and promotions, applied on the server only (Commerce Studio 2027).

- **Kinds:** percentage (basis points) or a fixed amount in one currency. Nothing is
  converted: a fixed USD discount only applies to USD orders.
- **Scope:** the whole cart, chosen products, categories or product types. The discount is
  computed on the eligible lines and shared across them (whole cents; remainder to the
  largest line) so revenue by product stays exact.
- **Stacking rule:** one promotion per order. A code the customer enters replaces any
  automatic promotion; among automatic promotions the largest discount wins.
- **Limits:** start/end dates, minimum order subtotal, first purchase only, a global limit
  and a per-customer limit. The global count changes only through a conditional
  ``UPDATE … WHERE redemption_count < max_redemptions``; the per-customer limit is
  re-checked after the redemption row is inserted, inside the same transaction, so two
  concurrent checkouts can never both exceed it.
- **Totals:** never negative, and never below the provider's minimum charge (Paystack:
  USD 2.00, KES 3.00): such a code is refused rather than silently capped.
- **Lifecycle:** reserved when the order is created, redeemed when the payment is verified,
  released (and the count given back) when the order is cancelled or expires unpaid.
"""

from __future__ import annotations

import re
import secrets
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, update

from ...auth.permissions import Permission as P
from ...auth.rbac import effective_permissions
from ...commerce.currency import CURRENCIES, MAX_AMOUNT_MINOR, money, parse_major
from ...extensions import db
from ...models import (
    Customer,
    Order,
    OrderItem,
    Product,
    Promotion,
    PromotionRedemption,
    User,
)
from ...models.promotions import PROMOTION_SCOPES, PROMOTION_STATUSES
from ...utils.errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from .. import audit_service
from ..serializers import iso

CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9_-]{2,39}$")
PROVIDER_MINIMUM_MINOR = {"USD": 200, "KES": 300}
PAID_STATUSES = ("paid", "partially_refunded", "refunded")


class PromotionRefused(Exception):
    """A code that cannot be used for this cart (message is customer-facing)."""


def _now() -> datetime:
    return datetime.now(UTC)


def normalise_code(value: Any) -> str:
    return re.sub(r"\s+", "", str(value or "")).upper()


# ---- evaluation ----------------------------------------------------------------------------


def _live(promotion: Promotion, now: datetime) -> bool:
    if promotion.status != "active":
        return False
    if promotion.starts_at and promotion.starts_at > now:
        return False
    return not (promotion.ends_at and promotion.ends_at <= now)


def _eligible(promotion: Promotion, lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    values = set(promotion.scope_values or [])
    if promotion.scope == "all":
        return lines
    if promotion.scope == "products":
        return [line for line in lines if line["product"].public_id in values]
    if promotion.scope == "product_types":
        return [line for line in lines if line["product"].product_type in values]
    return [line for line in lines if {c.slug for c in line["product"].categories} & values]


def _customer_uses(promotion: Promotion, customer: Customer | None) -> int:
    if customer is None:
        return 0
    return int(
        db.session.scalar(
            select(func.count(PromotionRedemption.id)).where(
                PromotionRedemption.promotion_id == promotion.id,
                PromotionRedemption.customer_id == customer.id,
                PromotionRedemption.status != "released",
            )
        )
        or 0
    )


def _has_paid_order(customer: Customer | None) -> bool:
    if customer is None:
        return False
    return bool(
        db.session.scalar(
            select(Order.id)
            .where(
                Order.customer_id == customer.id,
                Order.status.in_(PAID_STATUSES),
                Order.kind == "purchase",
            )
            .limit(1)
        )
    )


def evaluate(
    promotion: Promotion,
    lines: list[dict[str, Any]],
    currency: str,
    customer: Customer | None,
) -> dict[str, Any]:
    """Discount for these priced lines ({product, amount_minor}); raises PromotionRefused."""
    now = _now()
    if not _live(promotion, now):
        if promotion.ends_at and promotion.ends_at <= now:
            raise PromotionRefused("This code has expired.")
        raise PromotionRefused("This code isn't valid.")
    if promotion.kind == "fixed" and promotion.currency != currency:
        raise PromotionRefused(f"This code can't be used for payments in {currency}.")
    subtotal = sum(line["amount_minor"] for line in lines)
    if promotion.min_subtotal_minor:
        if promotion.currency != currency:
            raise PromotionRefused(f"This code can't be used for payments in {currency}.")
        if subtotal < promotion.min_subtotal_minor:
            minimum = money(promotion.min_subtotal_minor, currency)["formatted"]
            raise PromotionRefused(f"This code needs an order of at least {minimum}.")
    if promotion.max_redemptions is not None and (
        promotion.redemption_count >= promotion.max_redemptions
    ):
        raise PromotionRefused("This code has reached its usage limit.")
    if promotion.max_per_customer is not None and (
        _customer_uses(promotion, customer) >= promotion.max_per_customer
    ):
        raise PromotionRefused("You've already used this code.")
    if promotion.first_purchase_only and _has_paid_order(customer):
        raise PromotionRefused("This code is for a first purchase only.")
    eligible = _eligible(promotion, lines)
    base = sum(line["amount_minor"] for line in eligible)
    if base <= 0:
        raise PromotionRefused("This code doesn't apply to the items in your cart.")
    if promotion.kind == "percentage":
        discount = base * int(promotion.percent_bp or 0) // 10000
    else:
        discount = min(int(promotion.amount_minor or 0), base)
    if discount <= 0:
        raise PromotionRefused("This code doesn't change the price of your cart.")
    minimum = PROVIDER_MINIMUM_MINOR.get(currency, 1)
    if subtotal - discount < minimum:
        raise PromotionRefused("This code can't be used for an order this small.")
    return {
        "promotion": promotion,
        "discount_minor": discount,
        "allocations": _allocate(discount, eligible),
    }


def _allocate(discount: int, eligible: list[dict[str, Any]]) -> dict[str, int]:
    """Share the discount across eligible lines in whole cents (remainder to the largest)."""
    base = sum(line["amount_minor"] for line in eligible)
    shares = {
        line["product"].public_id: discount * line["amount_minor"] // base for line in eligible
    }
    remainder = discount - sum(shares.values())
    if remainder:
        largest = max(eligible, key=lambda line: line["amount_minor"])
        shares[largest["product"].public_id] += remainder
    return {k: v for k, v in shares.items() if v}


def best_for_cart(
    code: str | None,
    lines: list[dict[str, Any]],
    currency: str,
    customer: Customer | None,
) -> dict[str, Any] | None:
    """The entered code (raises PromotionRefused when unusable), else the best automatic."""
    if not lines:
        return None
    code = normalise_code(code)
    if code:
        promotion = db.session.scalar(select(Promotion).where(Promotion.code == code))
        if promotion is None or promotion.status in ("draft", "archived"):
            raise PromotionRefused("This code isn't valid.")
        return evaluate(promotion, lines, currency, customer)
    best = None
    for promotion in db.session.scalars(
        select(Promotion).where(Promotion.status == "active", Promotion.automatic.is_(True))
    ):
        try:
            result = evaluate(promotion, lines, currency, customer)
        except PromotionRefused:
            continue
        if best is None or result["discount_minor"] > best["discount_minor"]:
            best = result
    return best


def public_summary(applied: dict[str, Any] | None, currency: str) -> dict[str, Any] | None:
    if not applied:
        return None
    promotion = applied["promotion"]
    return {
        "code": promotion.code or "",
        "automatic": promotion.automatic and not promotion.code,
        "label": promotion.name,
        "discount": money(applied["discount_minor"], currency),
        "allocations": applied["allocations"],
    }


# ---- order lifecycle -------------------------------------------------------------------------


def reserve(order: Order, applied: dict[str, Any], customer: Customer) -> None:
    """Inside the order transaction: take one use of the promotion, or refuse."""
    promotion = applied["promotion"]
    result = db.session.execute(
        update(Promotion)
        .where(
            Promotion.id == promotion.id,
            Promotion.status == "active",
            (Promotion.max_redemptions.is_(None))
            | (Promotion.redemption_count < Promotion.max_redemptions),
        )
        .values(redemption_count=Promotion.redemption_count + 1)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        raise ConflictError(
            "This code has just reached its usage limit. Please review your cart.",
            details={"code": "promotion_unavailable"},
        )
    now = _now()
    db.session.add(
        PromotionRedemption(
            promotion_id=promotion.id,
            order_id=order.id,
            customer_id=customer.id,
            code=promotion.code or "",
            currency=order.currency,
            discount_minor=applied["discount_minor"],
            status="reserved",
            mode=order.mode,
            created_at=now,
            updated_at=now,
        )
    )
    db.session.flush()
    if promotion.max_per_customer is not None and (
        _customer_uses(promotion, customer) > promotion.max_per_customer
    ):
        raise ConflictError(
            "You've already used this code.", details={"code": "promotion_unavailable"}
        )


def _redemption(order: Order) -> PromotionRedemption | None:
    return db.session.scalar(
        select(PromotionRedemption).where(PromotionRedemption.order_id == order.id)
    )


def redeem(order: Order) -> None:
    """The payment was verified: the use is final (re-taken if it had been released)."""
    row = _redemption(order)
    if row is None or row.status == "redeemed":
        return
    if row.status == "released":  # paid after expiry: the money was taken with the discount
        db.session.execute(
            update(Promotion)
            .where(Promotion.id == row.promotion_id)
            .values(redemption_count=Promotion.redemption_count + 1)
            .execution_options(synchronize_session=False)
        )
    row.status = "redeemed"
    row.updated_at = _now()


def release(order: Order) -> None:
    """The order was cancelled or expired unpaid: give the use back (once)."""
    row = _redemption(order)
    if row is None or row.status != "reserved":
        return
    result = db.session.execute(
        update(PromotionRedemption)
        .where(PromotionRedemption.id == row.id, PromotionRedemption.status == "reserved")
        .values(status="released", updated_at=_now())
        .execution_options(synchronize_session=False)
    )
    if result.rowcount == 1:
        db.session.execute(
            update(Promotion)
            .where(Promotion.id == row.promotion_id, Promotion.redemption_count > 0)
            .values(redemption_count=Promotion.redemption_count - 1)
            .execution_options(synchronize_session=False)
        )
    db.session.expire(row)


# ---- administration ------------------------------------------------------------------------


def _require(actor: User, permission: P) -> None:
    if permission.value not in effective_permissions(actor):
        raise ForbiddenError("You don't have permission to manage promotions.")


def promotion_dict(p: Promotion, *, stats: dict | None = None) -> dict[str, Any]:
    return {
        "id": p.public_id,
        "name": p.name,
        "code": p.code or "",
        "automatic": p.automatic,
        "kind": p.kind,
        "percent": f"{(p.percent_bp or 0) / 100:g}" if p.kind == "percentage" else None,
        "amount": money(p.amount_minor, p.currency) if p.kind == "fixed" else None,
        "currency": p.currency,
        "min_subtotal": money(p.min_subtotal_minor, p.currency)
        if p.min_subtotal_minor and p.currency
        else None,
        "scope": p.scope,
        "scope_values": list(p.scope_values or []),
        "first_purchase_only": p.first_purchase_only,
        "starts_at": iso(p.starts_at),
        "ends_at": iso(p.ends_at),
        "status": p.status,
        "live": _live(p, _now()),
        "max_redemptions": p.max_redemptions,
        "max_per_customer": p.max_per_customer,
        "redemption_count": p.redemption_count,
        "notes": p.notes,
        "lock_version": p.lock_version,
        "created_at": iso(p.created_at),
        "updated_at": iso(p.updated_at),
        **({"stats": stats} if stats is not None else {}),
    }


def _parse_dt(value: Any, field: str, errors: dict) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        errors[field] = ["Use a date and time such as 2027-01-01T00:00:00Z."]
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _positive_int(value: Any, field: str, errors: dict) -> int | None:
    if value in (None, ""):
        return None
    if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 1_000_000:
        errors[field] = ["Use a whole number from 1, or leave empty for no limit."]
        return None
    return value


FIELDS = {
    "name",
    "code",
    "automatic",
    "kind",
    "percent",
    "amount",
    "currency",
    "min_subtotal",
    "scope",
    "scope_values",
    "first_purchase_only",
    "starts_at",
    "ends_at",
    "status",
    "max_redemptions",
    "max_per_customer",
    "notes",
    "lock_version",
}


def _clean(data: Any, current: Promotion | None) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValidationError("Send the promotion as an object.")
    unknown = set(data) - FIELDS
    if unknown:
        raise ValidationError(details={"_unknown": [f"Unknown: {', '.join(sorted(unknown))}."]})

    def get(key, default=None):
        if key in data:
            return data[key]
        if current is None:
            return default
        return {
            "percent": f"{(current.percent_bp or 0) / 100:g}" if current.percent_bp else None,
            "amount": None,
            "min_subtotal": None,
        }.get(key, getattr(current, key, default))

    errors: dict[str, list[str]] = {}
    out: dict[str, Any] = {}
    name = str(get("name") or "").strip()
    if not 2 <= len(name) <= 120:
        errors["name"] = ["Give the promotion a name (2–120 characters)."]
    out["name"] = name
    automatic = bool(get("automatic", False))
    code = normalise_code(get("code"))
    if code and not CODE_RE.match(code):
        errors["code"] = ["Use 3–40 letters, digits, - or _ (e.g. WELCOME10)."]
    if not code and not automatic:
        errors["code"] = ["Enter a code, or make the promotion automatic."]
    out["code"] = code or None
    out["automatic"] = automatic
    kind = get("kind", "percentage")
    if kind not in ("percentage", "fixed"):
        errors["kind"] = ["Choose percentage or fixed."]
    out["kind"] = kind
    currency = str(get("currency") or "").upper() or None
    if currency and currency not in CURRENCIES:
        errors["currency"] = ["Choose a supported currency."]
    out["currency"] = currency
    out["percent_bp"] = None
    out["amount_minor"] = None
    if kind == "percentage":
        try:
            from decimal import Decimal

            pct = Decimal(str(get("percent") or ""))
            bp = pct * 100
            if bp != bp.to_integral_value() or not 1 <= bp <= 10000:
                raise ValueError
            out["percent_bp"] = int(bp)
        except (ValueError, ArithmeticError):
            errors["percent"] = ["Enter a percentage from 0.01 to 100, e.g. 15."]
    elif kind == "fixed":
        if not currency:
            errors["currency"] = ["A fixed discount needs its currency, e.g. USD."]
        else:
            raw = data.get("amount") if "amount" in data else None
            if raw is None and current is not None and current.kind == "fixed":
                out["amount_minor"] = current.amount_minor
            else:
                try:
                    amount = parse_major(str(raw or ""), currency)
                    if not 0 < amount <= MAX_AMOUNT_MINOR:
                        raise ValueError
                    out["amount_minor"] = amount
                except (ValueError, ArithmeticError):
                    errors["amount"] = [f"Enter a {currency} amount such as 5.00."]
    if "min_subtotal" in data or current is None:
        raw = data.get("min_subtotal")
        if raw in (None, ""):
            out["min_subtotal_minor"] = None
        elif not currency:
            errors["min_subtotal"] = ["A minimum order amount needs a currency."]
        else:
            try:
                out["min_subtotal_minor"] = parse_major(str(raw), currency)
            except (ValueError, ArithmeticError):
                errors["min_subtotal"] = [f"Enter a {currency} amount such as 20.00."]
    scope = get("scope", "all")
    if scope not in PROMOTION_SCOPES:
        errors["scope"] = [f"Use one of: {', '.join(PROMOTION_SCOPES)}."]
    values = get("scope_values", []) or []
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        errors["scope_values"] = ["Send a list of identifiers."]
        values = []
    values = list(dict.fromkeys(v.strip() for v in values if v.strip()))[:200]
    if scope != "all" and not values:
        errors["scope_values"] = ["Choose at least one item for this scope."]
    if scope == "products" and values:
        found = set(
            db.session.scalars(select(Product.public_id).where(Product.public_id.in_(values)))
        )
        if missing := [v for v in values if v not in found]:
            errors["scope_values"] = [f"Unknown product(s): {', '.join(missing[:5])}."]
    out["scope"], out["scope_values"] = scope, (values if scope != "all" else [])
    out["first_purchase_only"] = bool(get("first_purchase_only", False))
    starts = _parse_dt(get("starts_at"), "starts_at", errors)
    ends = _parse_dt(get("ends_at"), "ends_at", errors)
    if starts and ends and ends <= starts:
        errors["ends_at"] = ["The end must be after the start."]
    out["starts_at"], out["ends_at"] = starts, ends
    status = get("status", "draft")
    if status not in PROMOTION_STATUSES:
        errors["status"] = [f"Use one of: {', '.join(PROMOTION_STATUSES)}."]
    out["status"] = status
    out["max_redemptions"] = _positive_int(get("max_redemptions"), "max_redemptions", errors)
    out["max_per_customer"] = _positive_int(get("max_per_customer"), "max_per_customer", errors)
    out["notes"] = str(get("notes") or "")[:1000]
    if code:
        clash = db.session.scalar(
            select(Promotion).where(
                Promotion.code == code,
                *([Promotion.id != current.id] if current is not None else []),
            )
        )
        if clash is not None:
            errors["code"] = ["Another promotion already uses this code."]
    if errors:
        raise ValidationError("The promotion needs attention.", details=errors)
    return out


def list_promotions(actor: User, status: str | None = None) -> list[dict[str, Any]]:
    _require(actor, P.PRODUCTS_VIEW)
    stmt = select(Promotion)
    if status:
        stmt = stmt.where(Promotion.status == status)
    return [promotion_dict(p) for p in db.session.scalars(stmt.order_by(Promotion.id.desc()))]


def get_promotion(public_id: str) -> Promotion:
    promotion = db.session.scalar(select(Promotion).where(Promotion.public_id == public_id))
    if promotion is None:
        raise NotFoundError("Promotion not found.")
    return promotion


def create(data: Any, actor: User) -> Promotion:
    _require(actor, P.PRODUCTS_MANAGE_PRICES)
    clean = _clean(data, None)
    promotion = Promotion(
        public_id=secrets.token_hex(8),
        created_by_id=actor.id,
        updated_by_id=actor.id,
        redemption_count=0,
        **clean,
    )
    db.session.add(promotion)
    db.session.flush()
    audit_service.record(
        "promotion.created", "promotion", promotion.id, actor=actor, details=_audit(promotion)
    )
    return promotion


def update_promotion(promotion: Promotion, data: Any, actor: User) -> Promotion:
    _require(actor, P.PRODUCTS_MANAGE_PRICES)
    version = data.get("lock_version") if isinstance(data, dict) else None
    if version != promotion.lock_version:
        raise ConflictError(
            "Someone else changed this promotion. Reload before saving.",
            details={"lock_version": promotion.lock_version},
        )
    if promotion.status == "archived" and data.get("status") not in ("draft", "paused"):
        raise ConflictError("Restore this promotion before changing it.")
    before = _audit(promotion)
    clean = _clean(data, promotion)
    # The value of a promotion that has been used is fixed (orders refer to it): pause it
    # and duplicate it instead.
    if promotion.redemption_count and any(
        clean[k] != getattr(promotion, k)
        for k in ("kind", "percent_bp", "amount_minor", "currency", "code")
    ):
        raise ConflictError(
            "This promotion has been used, so its code and value can't change. "
            "Pause it and duplicate it instead."
        )
    for key, value in clean.items():
        setattr(promotion, key, value)
    promotion.lock_version += 1
    promotion.updated_by_id = actor.id
    db.session.flush()
    audit_service.record(
        "promotion.updated",
        "promotion",
        promotion.id,
        actor=actor,
        details={"before": before, "after": _audit(promotion)},
    )
    return promotion


def duplicate(promotion: Promotion, actor: User) -> Promotion:
    _require(actor, P.PRODUCTS_MANAGE_PRICES)
    copy = Promotion(
        public_id=secrets.token_hex(8),
        name=f"{promotion.name} (copy)"[:120],
        code=None if promotion.automatic else _unique_copy_code(promotion.code or "PROMO"),
        automatic=promotion.automatic,
        kind=promotion.kind,
        percent_bp=promotion.percent_bp,
        amount_minor=promotion.amount_minor,
        currency=promotion.currency,
        min_subtotal_minor=promotion.min_subtotal_minor,
        scope=promotion.scope,
        scope_values=list(promotion.scope_values or []),
        first_purchase_only=promotion.first_purchase_only,
        starts_at=None,
        ends_at=None,
        status="draft",
        max_redemptions=promotion.max_redemptions,
        max_per_customer=promotion.max_per_customer,
        redemption_count=0,
        notes=promotion.notes,
        created_by_id=actor.id,
        updated_by_id=actor.id,
    )
    db.session.add(copy)
    db.session.flush()
    audit_service.record(
        "promotion.duplicated",
        "promotion",
        copy.id,
        actor=actor,
        details={"from": promotion.public_id},
    )
    return copy


def _unique_copy_code(code: str) -> str:
    base = code[:34]
    for n in range(2, 100):
        candidate = f"{base}-{n}"
        if not db.session.scalar(select(Promotion.id).where(Promotion.code == candidate)):
            return candidate
    return f"{base}-{secrets.token_hex(2).upper()}"


def _audit(p: Promotion) -> dict[str, Any]:
    return {
        "name": p.name,
        "code": p.code,
        "automatic": p.automatic,
        "kind": p.kind,
        "percent_bp": p.percent_bp,
        "amount_minor": p.amount_minor,
        "currency": p.currency,
        "scope": p.scope,
        "status": p.status,
        "max_redemptions": p.max_redemptions,
        "max_per_customer": p.max_per_customer,
    }


def report(actor: User, mode: str = "live") -> list[dict[str, Any]]:
    """Per promotion and currency: redeemed orders and discount given (never mixed)."""
    _require(actor, P.FINANCE_VIEW)
    if mode not in ("live", "test"):
        raise ValidationError(details={"mode": ["Use live or test."]})
    rows = db.session.execute(
        select(
            PromotionRedemption.promotion_id,
            PromotionRedemption.currency,
            func.count(PromotionRedemption.id),
            func.coalesce(func.sum(PromotionRedemption.discount_minor), 0),
            func.coalesce(func.sum(Order.total_minor), 0),
        )
        .join(Order, Order.id == PromotionRedemption.order_id)
        .where(PromotionRedemption.status == "redeemed", PromotionRedemption.mode == mode)
        .group_by(PromotionRedemption.promotion_id, PromotionRedemption.currency)
    )
    by_id = {p.id: p for p in db.session.scalars(select(Promotion))}
    out = []
    for promotion_id, currency, orders, discount, revenue in rows:
        p = by_id.get(promotion_id)
        out.append(
            {
                "promotion": p.public_id if p else None,
                "name": p.name if p else "",
                "code": (p.code or "") if p else "",
                "currency": currency,
                "orders": int(orders),
                "discount": money(int(discount), currency),
                "order_revenue": money(int(revenue), currency),
            }
        )
    return sorted(out, key=lambda r: (r["name"], r["currency"]))


def order_items_by_product(order: Order) -> dict[str, OrderItem]:
    return {i.product_public_id: i for i in order.items}
