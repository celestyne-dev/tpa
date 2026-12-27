"""Commerce Studio 2027: promotions and USD-first commerce.

Revision ID: a9e4c7b2d518
Revises: d8f3a6b1c274
Create Date: 2026-12-27

Additive only:

- new tables ``promotions`` and ``promotion_redemptions``;
- ``orders.promotion_id`` (nullable) and ``orders.promotion_code`` (default ``''``).

No existing row is changed: products, prices, orders, payments, refunds, receipts and
subscriptions keep their amounts and currencies (USD-first is a settings default and an
administrator-driven price migration, never a data conversion). The previous release
ignores the new tables and columns, so the application can be rolled back without a
database downgrade.

Downgrade (manual only, never run by the deployment scripts) drops the new columns and
tables; promotion definitions and redemption history are then lost.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import Text
from sqlalchemy.dialects import postgresql

JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=Text()), "postgresql")

revision = "a9e4c7b2d518"
down_revision = "d8f3a6b1c274"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "promotions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("public_id", sa.String(length=24), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=True),
        sa.Column("automatic", sa.Boolean(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("percent_bp", sa.Integer(), nullable=True),
        sa.Column("amount_minor", sa.BigInteger(), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=True),
        sa.Column("min_subtotal_minor", sa.BigInteger(), nullable=True),
        sa.Column("scope", sa.String(length=20), nullable=False),
        sa.Column("scope_values", JSON, nullable=False),
        sa.Column("first_purchase_only", sa.Boolean(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("max_redemptions", sa.Integer(), nullable=True),
        sa.Column("max_per_customer", sa.Integer(), nullable=True),
        sa.Column("redemption_count", sa.Integer(), nullable=False),
        sa.Column("notes", sa.String(length=1000), nullable=False),
        sa.Column("lock_version", sa.Integer(), nullable=False),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("updated_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('percentage', 'fixed')", name=op.f("ck_promotions_kind_valid")
        ),
        sa.CheckConstraint(
            "scope IN ('all', 'products', 'categories', 'product_types')",
            name=op.f("ck_promotions_scope_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'active', 'paused', 'archived')",
            name=op.f("ck_promotions_status_valid"),
        ),
        sa.CheckConstraint(
            "(kind = 'percentage' AND percent_bp BETWEEN 1 AND 10000 AND amount_minor IS NULL)"
            " OR (kind = 'fixed' AND amount_minor > 0 AND currency IS NOT NULL)",
            name=op.f("ck_promotions_value_valid"),
        ),
        sa.CheckConstraint("redemption_count >= 0", name=op.f("ck_promotions_count_non_negative")),
        sa.CheckConstraint(
            "max_redemptions IS NULL OR max_redemptions > 0",
            name=op.f("ck_promotions_max_redemptions_positive"),
        ),
        sa.CheckConstraint(
            "max_per_customer IS NULL OR max_per_customer > 0",
            name=op.f("ck_promotions_max_per_customer"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"],
            ["users.id"],
            name=op.f("fk_promotions_created_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by_id"],
            ["users.id"],
            name=op.f("fk_promotions_updated_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_promotions")),
        sa.UniqueConstraint("code", name=op.f("uq_promotions_code")),
        sa.UniqueConstraint("public_id", name=op.f("uq_promotions_public_id")),
    )
    with op.batch_alter_table("promotions", schema=None) as batch_op:
        batch_op.create_index(
            "ix_promotions_status_automatic", ["status", "automatic"], unique=False
        )

    op.create_table(
        "promotion_redemptions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("promotion_id", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("discount_minor", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("mode", sa.String(length=10), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('reserved', 'redeemed', 'released')",
            name=op.f("ck_promotion_redemptions_status_valid"),
        ),
        sa.CheckConstraint(
            "discount_minor > 0", name=op.f("ck_promotion_redemptions_discount_positive")
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"],
            ["customers.id"],
            name=op.f("fk_promotion_redemptions_customer_id_customers"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name=op.f("fk_promotion_redemptions_order_id_orders"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["promotion_id"],
            ["promotions.id"],
            name=op.f("fk_promotion_redemptions_promotion_id_promotions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_promotion_redemptions")),
        sa.UniqueConstraint("order_id", name="uq_promotion_redemptions_order"),
    )
    with op.batch_alter_table("promotion_redemptions", schema=None) as batch_op:
        batch_op.create_index(
            "ix_promotion_redemptions_customer",
            ["promotion_id", "customer_id", "status"],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f("ix_promotion_redemptions_customer_id"), ["customer_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_promotion_redemptions_promotion_id"), ["promotion_id"], unique=False
        )

    with op.batch_alter_table("orders", schema=None) as batch_op:
        batch_op.add_column(sa.Column("promotion_id", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column("promotion_code", sa.String(length=40), server_default="", nullable=False)
        )
        batch_op.create_foreign_key(
            batch_op.f("fk_orders_promotion_id_promotions"),
            "promotions",
            ["promotion_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade():
    with op.batch_alter_table("orders", schema=None) as batch_op:
        batch_op.drop_constraint(
            batch_op.f("fk_orders_promotion_id_promotions"), type_="foreignkey"
        )
        batch_op.drop_column("promotion_code")
        batch_op.drop_column("promotion_id")
    with op.batch_alter_table("promotion_redemptions", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_promotion_redemptions_promotion_id"))
        batch_op.drop_index(batch_op.f("ix_promotion_redemptions_customer_id"))
        batch_op.drop_index("ix_promotion_redemptions_customer")
    op.drop_table("promotion_redemptions")
    with op.batch_alter_table("promotions", schema=None) as batch_op:
        batch_op.drop_index("ix_promotions_status_automatic")
    op.drop_table("promotions")
