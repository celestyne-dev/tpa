"""Discounts and promotions (Commerce Studio 2027). Applied on the server only."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..extensions import db
from .base import TimestampMixin
from .types import JSONType, UTCDateTime

PROMOTION_KINDS = ("percentage", "fixed")
PROMOTION_SCOPES = ("all", "products", "categories", "product_types")
PROMOTION_STATUSES = ("draft", "active", "paused", "archived")
REDEMPTION_STATUSES = ("reserved", "redeemed", "released")


class Promotion(TimestampMixin, db.Model):
    """A percentage or fixed discount, entered as a code or applied automatically.

    Stacking rule: an order carries at most one promotion. A code the customer enters is
    used instead of an automatic promotion; among automatic ones the larger discount wins.
    """

    __tablename__ = "promotions"
    __table_args__ = (
        CheckConstraint(f"kind IN {PROMOTION_KINDS}", name="kind_valid"),
        CheckConstraint(f"scope IN {PROMOTION_SCOPES}", name="scope_valid"),
        CheckConstraint(f"status IN {PROMOTION_STATUSES}", name="status_valid"),
        CheckConstraint(
            "(kind = 'percentage' AND percent_bp BETWEEN 1 AND 10000 AND amount_minor IS NULL)"
            " OR (kind = 'fixed' AND amount_minor > 0 AND currency IS NOT NULL)",
            name="value_valid",
        ),
        CheckConstraint("redemption_count >= 0", name="count_non_negative"),
        CheckConstraint(
            "max_redemptions IS NULL OR max_redemptions > 0", name="max_redemptions_positive"
        ),
        CheckConstraint(
            "max_per_customer IS NULL OR max_per_customer > 0", name="max_per_customer"
        ),
        Index("ix_promotions_status_automatic", "status", "automatic"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(24), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    # Upper-case code customers type; NULL for automatic promotions without a code.
    code: Mapped[str | None] = mapped_column(String(40), unique=True, nullable=True)
    automatic: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    percent_bp: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 1500 = 15%
    amount_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    # Fixed discounts and minimum order amounts are in one currency (never converted).
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    min_subtotal_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    scope: Mapped[str] = mapped_column(String(20), default="all", nullable=False)
    # Product public ids, category slugs or product type keys, depending on scope.
    scope_values: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    first_purchase_only: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    starts_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)
    max_redemptions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_per_customer: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Reserved + redeemed; changed only by conditional updates (never over the limit).
    redemption_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    notes: Mapped[str] = mapped_column(String(1000), default="", nullable=False)
    lock_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class PromotionRedemption(db.Model):
    """One promotion on one order: reserved at checkout, redeemed when the payment is
    verified, released when the order is cancelled or expires unpaid."""

    __tablename__ = "promotion_redemptions"
    __table_args__ = (
        UniqueConstraint("order_id", name="uq_promotion_redemptions_order"),
        CheckConstraint(f"status IN {REDEMPTION_STATUSES}", name="status_valid"),
        CheckConstraint("discount_minor > 0", name="discount_positive"),
        Index("ix_promotion_redemptions_customer", "promotion_id", "customer_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    promotion_id: Mapped[int] = mapped_column(
        ForeignKey("promotions.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    code: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    discount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="reserved", nullable=False)
    mode: Mapped[str] = mapped_column(String(10), default="test", nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)

    promotion: Mapped[Promotion] = relationship(lazy="joined")
