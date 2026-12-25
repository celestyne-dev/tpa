"""Content imports: import history, staged packages and guarded undo.

Revision ID: a4d7e2c9b630
Revises: c3e9a5f17b42
Create Date: 2026-12-25

Additive only: one new table, ``content_imports``. No existing table or row changes.
Downgrade drops the table (and with it the import history; imported content itself is
ordinary articles/courses/products and is kept).
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a4d7e2c9b630"
down_revision = "c3e9a5f17b42"
branch_labels = None
depends_on = None

KINDS = "('article', 'programme', 'product', 'quotes')"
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


def downgrade():
    op.drop_index("ix_content_imports_status", table_name="content_imports")
    op.drop_index("ix_content_imports_checksum", table_name="content_imports")
    op.drop_index("ix_content_imports_created_by_id", table_name="content_imports")
    op.drop_table("content_imports")
