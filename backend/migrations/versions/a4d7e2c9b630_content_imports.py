"""Publishing Studio: content imports (history, staged packages, guarded undo) and
programme formats.

Revision ID: a4d7e2c9b630
Revises: c3e9a5f17b42
Create Date: 2026-12-25

Additive only:

- new tables ``content_imports`` and ``product_samples`` (free public samples, kept
  apart from paid product files and entitlements);
- ``courses.format`` (course | masterclass | workshop | series | challenge |
  guided_programme), NOT NULL with server default ``course``: every existing course
  becomes a "course", exactly as it is presented today.

Downgrade drops the tables (the import history and sample files' records; imported content itself is ordinary
articles/courses/products and is kept) and the column (formats other than "course" are
lost; the courses themselves are kept).
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a4d7e2c9b630"
down_revision = "c3e9a5f17b42"
branch_labels = None
depends_on = None

KINDS = "('article', 'programme', 'product', 'quotes', 'newsletter', 'page')"
STATUSES = "('previewed', 'committed', 'cancelled', 'undone', 'failed', 'expired')"


def _json():
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade():
    op.create_table(
        "content_imports",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("source_name", sa.String(length=200), nullable=False),
        sa.Column("source_format", sa.String(length=20), nullable=False),
        sa.Column("checksum", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("staged_key", sa.String(length=400), nullable=True),
        sa.Column("preview", _json(), nullable=False),
        sa.Column("records", _json(), nullable=False),
        sa.Column("error", sa.String(length=500), nullable=False),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("committed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("undone_by_id", sa.Integer(), nullable=True),
        sa.CheckConstraint(f"kind IN {KINDS}", name=op.f("ck_content_imports_kind_valid")),
        sa.CheckConstraint(f"status IN {STATUSES}", name=op.f("ck_content_imports_status_valid")),
        sa.CheckConstraint("size_bytes >= 0", name=op.f("ck_content_imports_size_non_negative")),
        sa.ForeignKeyConstraint(
            ["created_by_id"],
            ["users.id"],
            name=op.f("fk_content_imports_created_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["undone_by_id"],
            ["users.id"],
            name=op.f("fk_content_imports_undone_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_content_imports")),
    )
    op.create_index("ix_content_imports_created_by_id", "content_imports", ["created_by_id"])
    op.create_index("ix_content_imports_checksum", "content_imports", ["checksum"])
    op.create_index("ix_content_imports_status", "content_imports", ["status"])
    op.create_table(
        "product_samples",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("public_id", sa.String(length=32), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("storage_key", sa.String(length=300), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("file_format", sa.String(length=10), nullable=False),
        sa.Column("mime_type", sa.String(length=100), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("scan_status", sa.String(length=20), nullable=False),
        sa.Column("scanned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "scan_status IN ('not_configured', 'pending', 'clean', 'infected', 'error')",
            name=op.f("ck_product_samples_scan_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_product_samples_product_id_products"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"],
            ["users.id"],
            name=op.f("fk_product_samples_created_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_product_samples")),
        sa.UniqueConstraint("public_id", name=op.f("uq_product_samples_public_id")),
    )
    op.create_index("ix_product_samples_product", "product_samples", ["product_id"])
    # A plain ADD COLUMN on both PostgreSQL and SQLite (no table rebuild).
    op.add_column(
        "courses",
        sa.Column("format", sa.String(length=20), server_default="course", nullable=False),
    )


def _foreign_keys(enabled: bool) -> None:
    """SQLite drops a column by rebuilding ``courses``, which modules, lessons, enrolments
    and certificates reference: enforcement is paused meanwhile so nothing cascades (it can
    only change outside a transaction). PostgreSQL drops the column in place."""
    if op.get_bind().dialect.name == "sqlite":
        with op.get_context().autocommit_block():
            op.execute(f"PRAGMA foreign_keys={'ON' if enabled else 'OFF'}")


def downgrade():
    _foreign_keys(False)
    try:
        with op.batch_alter_table("courses") as batch_op:
            batch_op.drop_column("format")
    finally:
        _foreign_keys(True)
    op.drop_index("ix_product_samples_product", table_name="product_samples")
    op.drop_table("product_samples")
    op.drop_index("ix_content_imports_status", table_name="content_imports")
    op.drop_index("ix_content_imports_checksum", table_name="content_imports")
    op.drop_index("ix_content_imports_created_by_id", table_name="content_imports")
    op.drop_table("content_imports")
