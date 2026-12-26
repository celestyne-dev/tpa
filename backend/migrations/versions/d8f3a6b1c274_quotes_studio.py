"""TPA Quotes & Daily Inspiration Studio: the structured quote library.

Revision ID: d8f3a6b1c274
Revises: c5e1f7a2b948
Create Date: 2026-12-25

Additive only:

- new tables ``quotes``, ``quote_terms``, ``quote_term_links``, ``quote_term_topics``,
  ``quote_tags``, ``quote_revisions``, ``collection_quotes``, ``quote_links``,
  ``daily_quotes``, ``quote_saves``, ``quote_boards``, ``quote_board_items``,
  ``quote_image_templates``, ``quote_image_jobs``, ``quote_image_job_items``,
  ``quote_images``, ``quote_events_daily`` and ``quote_social_drafts``;
- ``content_imports.kind`` also accepts ``quote_library`` and ``daily_schedule``;
- data: the initial quote categories, emotional themes and affirmation categories
  (site configuration, editable; no quotes or demonstration content are created).

No existing row or column is changed: articles and quote collections, media, customers
and social posts are untouched. The previous release ignores the new tables, so the
application can be rolled back without a database downgrade (collections that use the new
``quote_list`` block then show their other blocks only).

Downgrade (manual only, never run by the deployment scripts) drops the new tables — quote
records, schedules, saves, boards, designs and counters are lost; generated graphics stay
in the Media Library — and removes the new kinds from the import history first.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d8f3a6b1c274"
down_revision = "c5e1f7a2b948"
branch_labels = None
depends_on = None

OLD_KINDS = ("article", "programme", "product", "quotes", "newsletter", "page", "learning_path")
NEW_KINDS = OLD_KINDS + ("quote_library", "daily_schedule")

QUOTE_CATEGORIES = [
    "Motivation and Inspiration",
    "Positive Thinking",
    "Self-Love",
    "Self-Worth",
    "Confidence",
    "Courage",
    "Healing",
    "Letting Go",
    "Resilience",
    "Gratitude",
    "Happiness",
    "Inner Peace",
    "Mindfulness",
    "Life Lessons",
    "Wisdom",
    "Personal Growth",
    "Discipline",
    "Consistency",
    "Success",
    "Ambition",
    "Love",
    "Relationships",
    "Boundaries",
    "Self-Respect",
    "Hope",
    "Encouragement",
    "New Beginnings",
    "Morning Motivation",
    "Patience",
    "Purpose",
    "Friendship",
    "Kindness",
    "Forgiveness",
    "Emotional Strength",
    "Overcoming Challenges",
]
EMOTIONAL_THEMES = [
    "Feeling overwhelmed",
    "Feeling lost",
    "Feeling lonely",
    "Feeling discouraged",
    "Feeling heartbroken",
    "Feeling disappointed",
    "Feeling exhausted",
    "Feeling anxious",
    "Feeling unappreciated",
    "Feeling uncertain",
    "Struggling with self-doubt",
    "Going through change",
    "Starting over",
    "Seeking peace",
    "Seeking confidence",
    "Looking for motivation",
    "Ready to grow",
    "Feeling grateful",
    "Celebrating progress",
    "Feeling hopeful",
]
AFFIRMATION_CATEGORIES = [
    "Self-love",
    "Self-worth",
    "Confidence",
    "Gratitude",
    "Inner peace",
    "Healing",
    "Morning mindset",
    "Evening reflection",
    "Personal growth",
    "Emotional resilience",
    "Career confidence",
    "New beginnings",
    "Positive thinking",
    "Purpose",
    "Healthy boundaries",
]


def _slug(name):
    import re

    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def upgrade():
    op.create_table(
        "quote_events_daily",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("event", sa.String(length=30), nullable=False),
        sa.Column("quote_id", sa.Integer(), nullable=False),
        sa.Column("collection_id", sa.Integer(), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "event IN ('copy', 'share', 'share_pinterest', 'share_whatsapp', 'share_native', 'share_link', 'download', 'save', 'daily_view', 'resource_click', 'permalink_view')",
            name=op.f("ck_quote_events_daily_event_valid"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quote_events_daily")),
        sa.UniqueConstraint("day", "event", "quote_id", "collection_id", name="uq_quote_events"),
    )
    with op.batch_alter_table("quote_events_daily", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_quote_events_daily_day"), ["day"], unique=False)
        batch_op.create_index("ix_quote_events_daily_quote", ["quote_id", "day"], unique=False)

    op.create_table(
        "quote_links",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("owner_type", sa.String(length=20), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("target_type", sa.String(length=20), nullable=False),
        sa.Column("target_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.CheckConstraint(
            "owner_type IN ('quote', 'collection', 'term')",
            name=op.f("ck_quote_links_owner_type_valid"),
        ),
        sa.CheckConstraint(
            "target_type IN ('article', 'product', 'course', 'learning_path', 'collection')",
            name=op.f("ck_quote_links_target_type_valid"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quote_links")),
        sa.UniqueConstraint(
            "owner_type", "owner_id", "target_type", "target_id", name="uq_quote_links_target"
        ),
    )
    with op.batch_alter_table("quote_links", schema=None) as batch_op:
        batch_op.create_index("ix_quote_links_owner", ["owner_type", "owner_id"], unique=False)

    op.create_table(
        "quote_boards",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["customer_id"],
            ["customers.id"],
            name=op.f("fk_quote_boards_customer_id_customers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quote_boards")),
    )
    with op.batch_alter_table("quote_boards", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_quote_boards_customer_id"), ["customer_id"], unique=False
        )

    op.create_table(
        "quote_image_jobs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("template_name", sa.String(length=120), nullable=False),
        sa.Column(
            "design",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column(
            "options",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("done", sa.Integer(), nullable=False),
        sa.Column("failed", sa.Integer(), nullable=False),
        sa.Column("bytes_written", sa.BigInteger(), nullable=False),
        sa.Column("error", sa.String(length=500), nullable=False),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'paused', 'completed', 'partial', 'failed', "
            "'cancelled')",
            name=op.f("ck_quote_image_jobs_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"],
            ["users.id"],
            name=op.f("fk_quote_image_jobs_created_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quote_image_jobs")),
    )
    with op.batch_alter_table("quote_image_jobs", schema=None) as batch_op:
        batch_op.create_index("ix_quote_image_jobs_status", ["status"], unique=False)

    op.create_table(
        "quote_image_templates",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("base_preset", sa.String(length=40), nullable=False),
        sa.Column(
            "settings",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('active', 'archived')", name=op.f("ck_quote_image_templates_status_valid")
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"],
            ["users.id"],
            name=op.f("fk_quote_image_templates_created_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quote_image_templates")),
    )
    op.create_table(
        "quote_terms",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=600), nullable=False),
        sa.Column("introduction", sa.Text(), nullable=False),
        sa.Column("image_id", sa.Integer(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("is_featured", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("seo_title", sa.String(length=200), nullable=True),
        sa.Column("seo_description", sa.String(length=320), nullable=True),
        sa.Column("canonical_url", sa.String(length=500), nullable=True),
        sa.Column("noindex", sa.Boolean(), nullable=False),
        sa.Column("index_approved", sa.Boolean(), nullable=False),
        sa.Column("approved_by_id", sa.Integer(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('category', 'emotion', 'affirmation')", name=op.f("ck_quote_terms_kind_valid")
        ),
        sa.CheckConstraint(
            "status IN ('active', 'archived')", name=op.f("ck_quote_terms_status_valid")
        ),
        sa.ForeignKeyConstraint(
            ["approved_by_id"],
            ["users.id"],
            name=op.f("fk_quote_terms_approved_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["image_id"],
            ["media_assets.id"],
            name=op.f("fk_quote_terms_image_id_media_assets"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quote_terms")),
        sa.UniqueConstraint("kind", "slug", name="uq_quote_terms_kind_slug"),
    )
    with op.batch_alter_table("quote_terms", schema=None) as batch_op:
        batch_op.create_index(
            "ix_quote_terms_kind_status_position", ["kind", "status", "position"], unique=False
        )

    op.create_table(
        "quotes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("public_id", sa.String(length=32), nullable=False),
        sa.Column("slug", sa.String(length=160), nullable=False),
        sa.Column("external_id", sa.String(length=100), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("content_type", sa.String(length=20), nullable=False),
        sa.Column("language", sa.String(length=12), nullable=False),
        sa.Column("author_name", sa.String(length=160), nullable=True),
        sa.Column("author_designation", sa.String(length=20), nullable=False),
        sa.Column("attribution", sa.String(length=300), nullable=False),
        sa.Column("source_title", sa.String(length=300), nullable=False),
        sa.Column("source_url", sa.String(length=1000), nullable=True),
        sa.Column("source_date", sa.String(length=20), nullable=False),
        sa.Column("editorial_notes", sa.Text(), nullable=False),
        sa.Column("verification_status", sa.String(length=20), nullable=False),
        sa.Column("verification_notes", sa.Text(), nullable=False),
        sa.Column("rights_status", sa.String(length=30), nullable=False),
        sa.Column("reviewer_id", sa.Integer(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approval_status", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("is_featured", sa.Boolean(), nullable=False),
        sa.Column("daily_eligible", sa.Boolean(), nullable=False),
        sa.Column("allow_social", sa.Boolean(), nullable=False),
        sa.Column("allow_downloads", sa.Boolean(), nullable=False),
        sa.Column("indexable", sa.Boolean(), nullable=False),
        sa.Column("reflection", sa.Text(), nullable=False),
        sa.Column("journal_prompt", sa.Text(), nullable=False),
        sa.Column("image_id", sa.Integer(), nullable=True),
        sa.Column("image_alt", sa.String(length=300), nullable=False),
        sa.Column("audio_url", sa.String(length=1000), nullable=True),
        sa.Column("audio_transcript", sa.Text(), nullable=False),
        sa.Column("social_caption", sa.Text(), nullable=False),
        sa.Column(
            "hashtags",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("normalized_text", sa.Text(), nullable=False),
        sa.Column("simhash", sa.BigInteger(), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("content_modified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lock_version", sa.Integer(), nullable=False),
        sa.Column(
            "pending_changes",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=True,
        ),
        sa.Column("pending_by_id", sa.Integer(), nullable=True),
        sa.Column("pending_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("updated_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "approval_status IN ('pending', 'approved', 'changes_requested')",
            name=op.f("ck_quotes_approval_valid"),
        ),
        sa.CheckConstraint(
            "author_designation IN ('original', 'attributed', 'disputed', 'unknown', 'tpa')",
            name=op.f("ck_quotes_designation_valid"),
        ),
        sa.CheckConstraint(
            "content_type IN ('tpa_original', 'attributed', 'affirmation', 'daily_reminder', 'reflection', 'journal_prompt', 'encouragement', 'message')",
            name=op.f("ck_quotes_content_type_valid"),
        ),
        sa.CheckConstraint(
            "rights_status IN ('not_established', 'tpa_original', 'licensed', 'permission_granted', 'public_domain_verified', 'attribution_required', 'restricted')",
            name=op.f("ck_quotes_rights_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'in_review', 'scheduled', 'published', 'archived')",
            name=op.f("ck_quotes_status_valid"),
        ),
        sa.CheckConstraint(
            "verification_status IN ('unverified', 'verified', 'disputed', 'not_applicable')",
            name=op.f("ck_quotes_verification_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"],
            ["users.id"],
            name=op.f("fk_quotes_created_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["image_id"],
            ["media_assets.id"],
            name=op.f("fk_quotes_image_id_media_assets"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_id"],
            ["users.id"],
            name=op.f("fk_quotes_reviewer_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by_id"],
            ["users.id"],
            name=op.f("fk_quotes_updated_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["pending_by_id"],
            ["users.id"],
            name=op.f("fk_quotes_pending_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quotes")),
        sa.UniqueConstraint("external_id", name=op.f("uq_quotes_external_id")),
        sa.UniqueConstraint("public_id", name=op.f("uq_quotes_public_id")),
        sa.UniqueConstraint("slug", name=op.f("uq_quotes_slug")),
    )
    with op.batch_alter_table("quotes", schema=None) as batch_op:
        batch_op.create_index("ix_quotes_author_name", ["author_name"], unique=False)
        batch_op.create_index(
            "ix_quotes_content_type_status", ["content_type", "status"], unique=False
        )
        batch_op.create_index("ix_quotes_fingerprint", ["fingerprint"], unique=False)
        batch_op.create_index(
            "ix_quotes_status_published_at", ["status", "published_at"], unique=False
        )

    op.create_table(
        "daily_quotes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("quote_id", sa.Integer(), nullable=False),
        sa.Column("note", sa.String(length=300), nullable=False),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('quote', 'affirmation')", name=op.f("ck_daily_quotes_kind_valid")
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"],
            ["users.id"],
            name=op.f("fk_daily_quotes_created_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["quote_id"],
            ["quotes.id"],
            name=op.f("fk_daily_quotes_quote_id_quotes"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_daily_quotes")),
        sa.UniqueConstraint("kind", "day", name="uq_daily_quotes_kind_day"),
    )
    with op.batch_alter_table("daily_quotes", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_daily_quotes_quote_id"), ["quote_id"], unique=False)

    op.create_table(
        "quote_board_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("board_id", sa.Integer(), nullable=False),
        sa.Column("quote_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["board_id"],
            ["quote_boards.id"],
            name=op.f("fk_quote_board_items_board_id_quote_boards"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["quote_id"],
            ["quotes.id"],
            name=op.f("fk_quote_board_items_quote_id_quotes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quote_board_items")),
        sa.UniqueConstraint("board_id", "quote_id", name="uq_quote_board_items_pair"),
    )
    with op.batch_alter_table("quote_board_items", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_quote_board_items_board_id"), ["board_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_quote_board_items_quote_id"), ["quote_id"], unique=False
        )

    op.create_table(
        "quote_image_job_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=False),
        sa.Column("quote_id", sa.Integer(), nullable=True),
        sa.Column("size_key", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("media_asset_id", sa.Integer(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("error", sa.String(length=500), nullable=False),
        sa.Column(
            "warnings",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("lease_owner", sa.String(length=80), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("bytes_written", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'done', 'failed', 'skipped', 'cancelled')",
            name=op.f("ck_quote_image_job_items_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["quote_image_jobs.id"],
            name=op.f("fk_quote_image_job_items_job_id_quote_image_jobs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["media_asset_id"],
            ["media_assets.id"],
            name=op.f("fk_quote_image_job_items_media_asset_id_media_assets"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["quote_id"],
            ["quotes.id"],
            name=op.f("fk_quote_image_job_items_quote_id_quotes"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quote_image_job_items")),
        sa.UniqueConstraint("job_id", "quote_id", "size_key", name="uq_quote_image_job_items"),
    )
    with op.batch_alter_table("quote_image_job_items", schema=None) as batch_op:
        batch_op.create_index(
            "ix_quote_image_job_items_job_status", ["job_id", "status"], unique=False
        )

    op.create_table(
        "quote_images",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("quote_id", sa.Integer(), nullable=False),
        sa.Column("media_asset_id", sa.Integer(), nullable=False),
        sa.Column("size_key", sa.String(length=30), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("template_name", sa.String(length=120), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("withheld_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("withheld_reason", sa.String(length=200), nullable=False),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["quote_image_jobs.id"],
            name=op.f("fk_quote_images_job_id_quote_image_jobs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["media_asset_id"],
            ["media_assets.id"],
            name=op.f("fk_quote_images_media_asset_id_media_assets"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["quote_id"],
            ["quotes.id"],
            name=op.f("fk_quote_images_quote_id_quotes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quote_images")),
        sa.UniqueConstraint("quote_id", "media_asset_id", name="uq_quote_images_pair"),
    )
    with op.batch_alter_table("quote_images", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_quote_images_media_asset_id"), ["media_asset_id"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_quote_images_quote_id"), ["quote_id"], unique=False)

    op.create_table(
        "quote_revisions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("quote_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "snapshot",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("note", sa.String(length=200), nullable=False),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by_id"],
            ["users.id"],
            name=op.f("fk_quote_revisions_created_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["quote_id"],
            ["quotes.id"],
            name=op.f("fk_quote_revisions_quote_id_quotes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quote_revisions")),
        sa.UniqueConstraint("quote_id", "version", name="uq_quote_revisions_version"),
    )
    with op.batch_alter_table("quote_revisions", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_quote_revisions_quote_id"), ["quote_id"], unique=False)

    op.create_table(
        "quote_saves",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("quote_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["customer_id"],
            ["customers.id"],
            name=op.f("fk_quote_saves_customer_id_customers"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["quote_id"],
            ["quotes.id"],
            name=op.f("fk_quote_saves_quote_id_quotes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quote_saves")),
        sa.UniqueConstraint("customer_id", "quote_id", name="uq_quote_saves_pair"),
    )
    with op.batch_alter_table("quote_saves", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_quote_saves_customer_id"), ["customer_id"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_quote_saves_quote_id"), ["quote_id"], unique=False)

    op.create_table(
        "quote_tags",
        sa.Column("quote_id", sa.Integer(), nullable=False),
        sa.Column("tag_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["quote_id"],
            ["quotes.id"],
            name=op.f("fk_quote_tags_quote_id_quotes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tag_id"], ["tags.id"], name=op.f("fk_quote_tags_tag_id_tags"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("quote_id", "tag_id", name=op.f("pk_quote_tags")),
    )
    op.create_table(
        "quote_term_links",
        sa.Column("quote_id", sa.Integer(), nullable=False),
        sa.Column("term_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["quote_id"],
            ["quotes.id"],
            name=op.f("fk_quote_term_links_quote_id_quotes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["term_id"],
            ["quote_terms.id"],
            name=op.f("fk_quote_term_links_term_id_quote_terms"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("quote_id", "term_id", name=op.f("pk_quote_term_links")),
    )
    with op.batch_alter_table("quote_term_links", schema=None) as batch_op:
        batch_op.create_index("ix_quote_term_links_term_id", ["term_id"], unique=False)

    op.create_table(
        "quote_term_topics",
        sa.Column("term_id", sa.Integer(), nullable=False),
        sa.Column("topic_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["term_id"],
            ["quote_terms.id"],
            name=op.f("fk_quote_term_topics_term_id_quote_terms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["topic_id"],
            ["topics.id"],
            name=op.f("fk_quote_term_topics_topic_id_topics"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("term_id", "topic_id", name=op.f("pk_quote_term_topics")),
    )
    op.create_table(
        "collection_quotes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("collection_id", sa.Integer(), nullable=False),
        sa.Column("quote_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "source IN ('block', 'extracted')", name=op.f("ck_collection_quotes_source_valid")
        ),
        sa.ForeignKeyConstraint(
            ["collection_id"],
            ["articles.id"],
            name=op.f("fk_collection_quotes_collection_id_articles"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["quote_id"],
            ["quotes.id"],
            name=op.f("fk_collection_quotes_quote_id_quotes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_collection_quotes")),
        sa.UniqueConstraint("collection_id", "quote_id", name="uq_collection_quotes_pair"),
    )
    with op.batch_alter_table("collection_quotes", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_collection_quotes_collection_id"), ["collection_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_collection_quotes_quote_id"), ["quote_id"], unique=False
        )

    op.create_table(
        "quote_social_drafts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("quote_id", sa.Integer(), nullable=False),
        sa.Column("platform", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("media_asset_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=100), nullable=False),
        sa.Column("caption", sa.Text(), nullable=False),
        sa.Column(
            "hashtags",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("campaign", sa.String(length=80), nullable=False),
        sa.Column("planned_for", sa.DateTime(timezone=True), nullable=True),
        sa.Column("social_post_id", sa.Integer(), nullable=True),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "platform IN ('pinterest', 'instagram')",
            name=op.f("ck_quote_social_drafts_platform_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'queued', 'discarded')",
            name=op.f("ck_quote_social_drafts_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"],
            ["users.id"],
            name=op.f("fk_quote_social_drafts_created_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["media_asset_id"],
            ["media_assets.id"],
            name=op.f("fk_quote_social_drafts_media_asset_id_media_assets"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["quote_id"],
            ["quotes.id"],
            name=op.f("fk_quote_social_drafts_quote_id_quotes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["social_post_id"],
            ["social_posts.id"],
            name=op.f("fk_quote_social_drafts_social_post_id_social_posts"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quote_social_drafts")),
    )
    with op.batch_alter_table("quote_social_drafts", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_quote_social_drafts_quote_id"), ["quote_id"], unique=False
        )
        batch_op.create_index(
            "ix_quote_social_drafts_status_planned", ["status", "planned_for"], unique=False
        )

    with op.batch_alter_table("content_imports") as batch_op:
        batch_op.drop_constraint(op.f("ck_content_imports_kind_valid"), type_="check")
        batch_op.create_check_constraint(
            op.f("ck_content_imports_kind_valid"), f"kind IN {NEW_KINDS}"
        )
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    terms = sa.table(
        "quote_terms",
        sa.column("kind", sa.String),
        sa.column("slug", sa.String),
        sa.column("name", sa.String),
        sa.column("description", sa.String),
        sa.column("introduction", sa.Text),
        sa.column("position", sa.Integer),
        sa.column("is_featured", sa.Boolean),
        sa.column("status", sa.String),
        sa.column("noindex", sa.Boolean),
        sa.column("index_approved", sa.Boolean),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    rows = []
    for kind, names in (
        ("category", QUOTE_CATEGORIES),
        ("emotion", EMOTIONAL_THEMES),
        ("affirmation", AFFIRMATION_CATEGORIES),
    ):
        for position, name in enumerate(names):
            rows.append(
                {
                    "kind": kind,
                    "slug": _slug(name),
                    "name": name,
                    "description": "",
                    "introduction": "",
                    "position": position,
                    "is_featured": False,
                    "status": "active",
                    "noindex": False,
                    "index_approved": False,
                    "created_at": now,
                    "updated_at": now,
                }
            )
    op.bulk_insert(terms, rows)


def downgrade():
    op.execute("DELETE FROM content_imports WHERE kind IN ('quote_library', 'daily_schedule')")
    with op.batch_alter_table("content_imports") as batch_op:
        batch_op.drop_constraint(op.f("ck_content_imports_kind_valid"), type_="check")
        batch_op.create_check_constraint(
            op.f("ck_content_imports_kind_valid"), f"kind IN {OLD_KINDS}"
        )
    with op.batch_alter_table("quote_social_drafts", schema=None) as batch_op:
        batch_op.drop_index("ix_quote_social_drafts_status_planned")
        batch_op.drop_index(batch_op.f("ix_quote_social_drafts_quote_id"))

    op.drop_table("quote_social_drafts")
    with op.batch_alter_table("collection_quotes", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_collection_quotes_quote_id"))
        batch_op.drop_index(batch_op.f("ix_collection_quotes_collection_id"))

    op.drop_table("collection_quotes")
    op.drop_table("quote_term_topics")
    with op.batch_alter_table("quote_term_links", schema=None) as batch_op:
        batch_op.drop_index("ix_quote_term_links_term_id")

    op.drop_table("quote_term_links")
    op.drop_table("quote_tags")
    with op.batch_alter_table("quote_saves", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_quote_saves_quote_id"))
        batch_op.drop_index(batch_op.f("ix_quote_saves_customer_id"))

    op.drop_table("quote_saves")
    with op.batch_alter_table("quote_revisions", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_quote_revisions_quote_id"))

    op.drop_table("quote_revisions")
    with op.batch_alter_table("quote_images", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_quote_images_quote_id"))
        batch_op.drop_index(batch_op.f("ix_quote_images_media_asset_id"))

    op.drop_table("quote_images")
    with op.batch_alter_table("quote_image_job_items", schema=None) as batch_op:
        batch_op.drop_index("ix_quote_image_job_items_job_status")

    op.drop_table("quote_image_job_items")
    with op.batch_alter_table("quote_board_items", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_quote_board_items_quote_id"))
        batch_op.drop_index(batch_op.f("ix_quote_board_items_board_id"))

    op.drop_table("quote_board_items")
    with op.batch_alter_table("daily_quotes", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_daily_quotes_quote_id"))

    op.drop_table("daily_quotes")
    with op.batch_alter_table("quotes", schema=None) as batch_op:
        batch_op.drop_index("ix_quotes_status_published_at")
        batch_op.drop_index("ix_quotes_fingerprint")
        batch_op.drop_index("ix_quotes_content_type_status")
        batch_op.drop_index("ix_quotes_author_name")

    op.drop_table("quotes")
    with op.batch_alter_table("quote_terms", schema=None) as batch_op:
        batch_op.drop_index("ix_quote_terms_kind_status_position")

    op.drop_table("quote_terms")
    op.drop_table("quote_image_templates")
    with op.batch_alter_table("quote_image_jobs", schema=None) as batch_op:
        batch_op.drop_index("ix_quote_image_jobs_status")

    op.drop_table("quote_image_jobs")
    with op.batch_alter_table("quote_boards", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_quote_boards_customer_id"))

    op.drop_table("quote_boards")
    with op.batch_alter_table("quote_links", schema=None) as batch_op:
        batch_op.drop_index("ix_quote_links_owner")

    op.drop_table("quote_links")
    with op.batch_alter_table("quote_events_daily", schema=None) as batch_op:
        batch_op.drop_index("ix_quote_events_daily_quote")
        batch_op.drop_index(batch_op.f("ix_quote_events_daily_day"))

    op.drop_table("quote_events_daily")
