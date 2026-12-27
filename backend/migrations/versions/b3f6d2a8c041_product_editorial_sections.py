"""Commerce Studio 2027: product editorial sections.

Revision ID: b3f6d2a8c041
Revises: a9e4c7b2d518
Create Date: 2026-12-27

Additive only: ``products.outcomes``, ``products.contents`` (table of contents) and
``products.related_article_slugs``, JSON lists defaulting to ``[]``. Existing products keep
every value; the previous release ignores the new columns.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import Text
from sqlalchemy.dialects import postgresql

JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=Text()), "postgresql")

revision = "b3f6d2a8c041"
down_revision = "a9e4c7b2d518"
branch_labels = None
depends_on = None

COLUMNS = ("outcomes", "contents", "related_article_slugs")


def upgrade():
    # Plain ADD COLUMN (no table rebuild on SQLite; other tables reference products).
    for name in COLUMNS:
        op.add_column(
            "products", sa.Column(name, JSON, nullable=False, server_default=sa.text("'[]'"))
        )


def downgrade():
    # Dropping columns rebuilds the table on SQLite; other tables reference products, so
    # foreign keys are paused for the rebuild and checked afterwards (as in a136d95dd67c).
    conn = op.get_bind()
    sqlite = conn.dialect.name == "sqlite"
    if sqlite:
        with op.get_context().autocommit_block():
            op.execute("PRAGMA foreign_keys=OFF")
    try:
        with op.batch_alter_table("products", schema=None) as batch_op:
            for name in reversed(COLUMNS):
                batch_op.drop_column(name)
        if sqlite:
            broken = conn.execute(sa.text("PRAGMA foreign_key_check")).fetchall()
            if broken:
                raise RuntimeError(f"Foreign keys broken by the table rebuild: {broken[:5]}")
    finally:
        if sqlite:
            with op.get_context().autocommit_block():
                op.execute("PRAGMA foreign_keys=ON")
