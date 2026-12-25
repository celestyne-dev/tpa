"""Learning paths and saved content templates (Publishing Studio phase 2).

Revision ID: c5e1f7a2b948
Revises: a4d7e2c9b630
Create Date: 2026-12-25

Additive only:

- new tables ``learning_paths``, ``learning_path_topics``, ``learning_path_items``,
  ``learning_path_enrollments`` and ``content_templates``;
- ``content_imports.kind`` also accepts ``learning_path``.

No existing row is changed. Courses, enrolments, progress, certificates, orders and
payments are untouched: a path only references courses (ON DELETE RESTRICT, so a course in
a path can't be hard-deleted).

Downgrade drops the new tables (learning paths, their learner starts and saved templates
are lost; courses and course progress are not affected) and removes learning-path rows
from the import history before restoring the previous ``kind`` check.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c5e1f7a2b948"
down_revision = "a4d7e2c9b630"
branch_labels = None
depends_on = None

OLD_KINDS = "('article', 'programme', 'product', 'quotes', 'newsletter', 'page')"
NEW_KINDS = "('article', 'programme', 'product', 'quotes', 'newsletter', 'page', 'learning_path')"
TEMPLATE_TYPES = (
    "('article', 'quotes', 'affirmations', 'course', 'masterclass', 'workshop', 'series', "
    "'challenge', 'guided_programme', 'learning_path', 'product', 'newsletter', 'page')"
)


def _json():
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def _ts(name, nullable=False):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _fk(col, table, name, ondelete):
    return sa.ForeignKeyConstraint([col], [f"{table}.id"], name=op.f(name), ondelete=ondelete)


def upgrade():
    op.create_table(
        "learning_paths",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("public_id", sa.String(length=32), nullable=False),
        sa.Column("slug", sa.String(length=200), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("subtitle", sa.String(length=240), nullable=False),
        sa.Column("summary", sa.String(length=400), nullable=False),
        sa.Column("description", _json(), nullable=False),
        sa.Column("introduction", sa.Text(), nullable=False),
        sa.Column("completion_guidance", sa.Text(), nullable=False),
        sa.Column("objectives", _json(), nullable=False),
        sa.Column("skills", _json(), nullable=False),
        sa.Column("audience", _json(), nullable=False),
        sa.Column("stages", _json(), nullable=False),
        sa.Column("level", sa.String(length=20), nullable=False),
        sa.Column("order_mode", sa.String(length=20), nullable=False),
        sa.Column("estimated_minutes", sa.Integer(), nullable=True),
        sa.Column("category_id", sa.Integer(), nullable=True),
        sa.Column("author_id", sa.Integer(), nullable=True),
        sa.Column("cover_media_id", sa.Integer(), nullable=True),
        sa.Column("thumbnail_media_id", sa.Integer(), nullable=True),
        sa.Column("social_image_id", sa.Integer(), nullable=True),
        sa.Column("is_featured", sa.Boolean(), nullable=False),
        sa.Column("seo_title", sa.String(length=200), nullable=True),
        sa.Column("meta_description", sa.String(length=320), nullable=True),
        sa.Column("noindex", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        _ts("published_at", True),
        _ts("first_published_at", True),
        _ts("archived_at", True),
        sa.Column("lock_version", sa.Integer(), nullable=False),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("updated_by_id", sa.Integer(), nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
        sa.CheckConstraint(
            "status IN ('draft', 'scheduled', 'published', 'archived')",
            name=op.f("ck_learning_paths_status_valid"),
        ),
        sa.CheckConstraint(
            "order_mode IN ('recommended', 'sequential')",
            name=op.f("ck_learning_paths_order_mode_valid"),
        ),
        sa.CheckConstraint(
            "level IN ('beginner', 'intermediate', 'advanced', 'all_levels')",
            name=op.f("ck_learning_paths_level_valid"),
        ),
        sa.CheckConstraint(
            "estimated_minutes IS NULL OR estimated_minutes > 0",
            name=op.f("ck_learning_paths_estimated_minutes_positive"),
        ),
        _fk(
            "category_id",
            "course_categories",
            "fk_learning_paths_category_id_course_categories",
            "SET NULL",
        ),
        _fk("author_id", "authors", "fk_learning_paths_author_id_authors", "RESTRICT"),
        _fk(
            "cover_media_id",
            "media_assets",
            "fk_learning_paths_cover_media_id_media_assets",
            "RESTRICT",
        ),
        _fk(
            "thumbnail_media_id",
            "media_assets",
            "fk_learning_paths_thumbnail_media_id_media_assets",
            "SET NULL",
        ),
        _fk(
            "social_image_id",
            "media_assets",
            "fk_learning_paths_social_image_id_media_assets",
            "SET NULL",
        ),
        _fk("created_by_id", "users", "fk_learning_paths_created_by_id_users", "SET NULL"),
        _fk("updated_by_id", "users", "fk_learning_paths_updated_by_id_users", "SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_learning_paths")),
        sa.UniqueConstraint("public_id", name=op.f("uq_learning_paths_public_id")),
        sa.UniqueConstraint("slug", name=op.f("uq_learning_paths_slug")),
    )
    op.create_index("ix_learning_paths_category_id", "learning_paths", ["category_id"])
    op.create_index("ix_learning_paths_author_id", "learning_paths", ["author_id"])
    op.create_index(
        "ix_learning_paths_status_featured", "learning_paths", ["status", "is_featured"]
    )
    op.create_table(
        "learning_path_topics",
        sa.Column("path_id", sa.Integer(), nullable=False),
        sa.Column("topic_id", sa.Integer(), nullable=False),
        _fk(
            "path_id", "learning_paths", "fk_learning_path_topics_path_id_learning_paths", "CASCADE"
        ),
        _fk("topic_id", "topics", "fk_learning_path_topics_topic_id_topics", "RESTRICT"),
        sa.PrimaryKeyConstraint("path_id", "topic_id", name=op.f("pk_learning_path_topics")),
    )
    op.create_table(
        "learning_path_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("path_id", sa.Integer(), nullable=False),
        sa.Column("course_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("stage_key", sa.String(length=60), nullable=True),
        sa.Column("required", sa.Boolean(), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=False),
        _fk(
            "path_id", "learning_paths", "fk_learning_path_items_path_id_learning_paths", "CASCADE"
        ),
        _fk("course_id", "courses", "fk_learning_path_items_course_id_courses", "RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_learning_path_items")),
        sa.UniqueConstraint("path_id", "course_id", name="uq_learning_path_items_course"),
        sa.UniqueConstraint("path_id", "position", name="uq_learning_path_items_position"),
    )
    op.create_index("ix_learning_path_items_course", "learning_path_items", ["course_id"])
    op.create_table(
        "learning_path_enrollments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("path_id", sa.Integer(), nullable=False),
        _ts("started_at"),
        _ts("completed_at", True),
        _ts("last_viewed_at", True),
        _fk(
            "customer_id",
            "customers",
            "fk_learning_path_enrollments_customer_id_customers",
            "CASCADE",
        ),
        _fk(
            "path_id",
            "learning_paths",
            "fk_learning_path_enrollments_path_id_learning_paths",
            "CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_learning_path_enrollments")),
        sa.UniqueConstraint("customer_id", "path_id", name="uq_learning_path_enrollments_learner"),
    )
    op.create_index("ix_learning_path_enrollments_path", "learning_path_enrollments", ["path_id"])
    op.create_table(
        "content_templates",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("public_id", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.String(length=600), nullable=False),
        sa.Column("content_type", sa.String(length=30), nullable=False),
        sa.Column("folder", sa.String(length=80), nullable=False),
        sa.Column("package", _json(), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=True),
        sa.Column("visibility", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("thumbnail_media_id", sa.Integer(), nullable=True),
        sa.Column("source_type", sa.String(length=30), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=True),
        sa.Column("updated_by_id", sa.Integer(), nullable=True),
        _ts("archived_at", True),
        _ts("created_at"),
        _ts("updated_at"),
        sa.CheckConstraint(
            f"content_type IN {TEMPLATE_TYPES}",
            name=op.f("ck_content_templates_content_type_valid"),
        ),
        sa.CheckConstraint(
            "visibility IN ('private', 'shared')",
            name=op.f("ck_content_templates_visibility_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('active', 'archived')", name=op.f("ck_content_templates_status_valid")
        ),
        _fk("owner_id", "users", "fk_content_templates_owner_id_users", "SET NULL"),
        _fk("updated_by_id", "users", "fk_content_templates_updated_by_id_users", "SET NULL"),
        _fk(
            "thumbnail_media_id",
            "media_assets",
            "fk_content_templates_thumbnail_media_id_media_assets",
            "SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_content_templates")),
        sa.UniqueConstraint("public_id", name=op.f("uq_content_templates_public_id")),
    )
    op.create_index(
        "ix_content_templates_type_status", "content_templates", ["content_type", "status"]
    )
    op.create_index("ix_content_templates_owner", "content_templates", ["owner_id"])
    with op.batch_alter_table("content_imports") as batch_op:
        batch_op.drop_constraint(op.f("ck_content_imports_kind_valid"), type_="check")
        batch_op.create_check_constraint(
            op.f("ck_content_imports_kind_valid"), f"kind IN {NEW_KINDS}"
        )


def downgrade():
    op.execute("DELETE FROM content_imports WHERE kind = 'learning_path'")
    with op.batch_alter_table("content_imports") as batch_op:
        batch_op.drop_constraint(op.f("ck_content_imports_kind_valid"), type_="check")
        batch_op.create_check_constraint(
            op.f("ck_content_imports_kind_valid"), f"kind IN {OLD_KINDS}"
        )
    op.drop_index("ix_content_templates_owner", table_name="content_templates")
    op.drop_index("ix_content_templates_type_status", table_name="content_templates")
    op.drop_table("content_templates")
    op.drop_index("ix_learning_path_enrollments_path", table_name="learning_path_enrollments")
    op.drop_table("learning_path_enrollments")
    op.drop_index("ix_learning_path_items_course", table_name="learning_path_items")
    op.drop_table("learning_path_items")
    op.drop_table("learning_path_topics")
    op.drop_index("ix_learning_paths_status_featured", table_name="learning_paths")
    op.drop_index("ix_learning_paths_author_id", table_name="learning_paths")
    op.drop_index("ix_learning_paths_category_id", table_name="learning_paths")
    op.drop_table("learning_paths")
