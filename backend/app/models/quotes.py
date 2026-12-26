"""TPA Quotes & Daily Inspiration Studio: the structured quote library.

Until this release a quote existed only as a line of text inside a quote collection
(``articles.content_type = 'quotes'``). Collections keep working exactly as before; this
module adds individual, reusable quote records next to them:

- ``Quote``: one quote, affirmation, reminder, reflection, journal prompt… with its own
  attribution, source, rights and review state. ``fingerprint`` (normalised text) is
  indexed for exact-duplicate detection and ``simhash`` for near-duplicate warnings.
- ``QuoteTerm``: the quote taxonomies, independent of editorial topics (optionally linked
  to them): quote categories, emotional themes and affirmation categories.
- ``CollectionQuote``: which collections reference which quotes (kept in step with the
  collection's ``quote_list`` blocks, plus quotes found by the extraction utility).
- ``QuoteRevision``: a snapshot per saved change (restore from the editor).
- ``QuoteLink``: recommended articles, resources, programmes and learning paths for a
  quote or a collection (only published targets are ever shown).
- ``DailyQuote``: Quote of the Day / Affirmation of the Day, one per kind and date in the
  configured timezone.
- ``QuoteSave`` / ``QuoteBoard`` / ``QuoteBoardItem``: a signed-in customer's private
  favourites and boards (erased with the account).
- ``QuoteImageTemplate`` / ``QuoteImageJob`` / ``QuoteImageJobItem`` / ``QuoteImage``:
  Image Studio designs, batch generation jobs and the generated Media Library assets.
- ``QuoteEventDaily``: anonymous daily counters for copy / share / download / save clicks
  (no visitor identifiers of any kind).
- ``QuoteSocialDraft``: caption drafts that only become a social post when an
  administrator queues them in Social Publishing.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..extensions import db
from .base import TimestampMixin
from .types import JSONType, UTCDateTime, utcnow

QUOTE_TYPES = (
    "tpa_original",
    "attributed",
    "affirmation",
    "daily_reminder",
    "reflection",
    "journal_prompt",
    "encouragement",
    "message",
)
QUOTE_STATUSES = ("draft", "in_review", "scheduled", "published", "archived")
# Who the named author is: the original author, a commonly attributed author (not yet
# confirmed), disputed, unknown/anonymous, or Think Positive Always itself.
AUTHOR_DESIGNATIONS = ("original", "attributed", "disputed", "unknown", "tpa")
VERIFICATION_STATUSES = ("unverified", "verified", "disputed", "not_applicable")
RIGHTS_STATUSES = (
    "not_established",
    "tpa_original",
    "licensed",
    "permission_granted",
    "public_domain_verified",
    "attribution_required",
    "restricted",
)
APPROVAL_STATUSES = ("pending", "approved", "changes_requested")
TERM_KINDS = ("category", "emotion", "affirmation")
TERM_STATUSES = ("active", "archived")
DAILY_KINDS = ("quote", "affirmation")
LINK_OWNER_TYPES = ("quote", "collection", "term")
LINK_TARGET_TYPES = ("article", "product", "course", "learning_path", "collection")
JOB_STATUSES = ("queued", "running", "paused", "completed", "partial", "failed", "cancelled")
JOB_ITEM_STATUSES = ("pending", "processing", "done", "failed", "skipped", "cancelled")
TEMPLATE_STATUSES = ("active", "archived")
QUOTE_EVENTS = (
    "copy",
    "share",
    "share_pinterest",
    "share_whatsapp",
    "share_native",
    "share_link",
    "download",
    "save",
    "daily_view",
    "resource_click",
    "permalink_view",
)
SOCIAL_DRAFT_STATUSES = ("draft", "queued", "discarded")

quote_term_links = Table(
    "quote_term_links",
    db.metadata,
    Column("quote_id", Integer, ForeignKey("quotes.id", ondelete="CASCADE"), primary_key=True),
    Column("term_id", Integer, ForeignKey("quote_terms.id", ondelete="CASCADE"), primary_key=True),
    Index("ix_quote_term_links_term_id", "term_id"),
)

quote_term_topics = Table(
    "quote_term_topics",
    db.metadata,
    Column("term_id", Integer, ForeignKey("quote_terms.id", ondelete="CASCADE"), primary_key=True),
    Column("topic_id", Integer, ForeignKey("topics.id", ondelete="CASCADE"), primary_key=True),
)

quote_tags = Table(
    "quote_tags",
    db.metadata,
    Column("quote_id", Integer, ForeignKey("quotes.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", Integer, ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class QuoteTerm(TimestampMixin, db.Model):
    """A quote category, emotional theme or affirmation category."""

    __tablename__ = "quote_terms"
    __table_args__ = (
        CheckConstraint(f"kind IN {TERM_KINDS}", name="kind_valid"),
        CheckConstraint(f"status IN {TERM_STATUSES}", name="status_valid"),
        UniqueConstraint("kind", "slug", name="uq_quote_terms_kind_slug"),
        Index("ix_quote_terms_kind_status_position", "kind", "status", "position"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(String(600), default="", nullable=False)
    # Original editorial introduction shown on the curated landing page.
    introduction: Mapped[str] = mapped_column(Text, default="", nullable=False)
    image_id: Mapped[int | None] = mapped_column(
        ForeignKey("media_assets.id", ondelete="SET NULL"), nullable=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)
    seo_title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    seo_description: Mapped[str | None] = mapped_column(String(320), nullable=True)
    canonical_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    noindex: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Landing pages are indexed (and listed in the sitemap) only once an editor approves
    # them and they have published quotes.
    index_approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    approved_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    image = relationship("MediaAsset", lazy="joined")
    topics = relationship("Topic", secondary=quote_term_topics, lazy="selectin")


class Quote(TimestampMixin, db.Model):
    __tablename__ = "quotes"
    __table_args__ = (
        CheckConstraint(f"content_type IN {QUOTE_TYPES}", name="content_type_valid"),
        CheckConstraint(f"status IN {QUOTE_STATUSES}", name="status_valid"),
        CheckConstraint(f"author_designation IN {AUTHOR_DESIGNATIONS}", name="designation_valid"),
        CheckConstraint(
            f"verification_status IN {VERIFICATION_STATUSES}", name="verification_valid"
        ),
        CheckConstraint(f"rights_status IN {RIGHTS_STATUSES}", name="rights_valid"),
        CheckConstraint(f"approval_status IN {APPROVAL_STATUSES}", name="approval_valid"),
        Index("ix_quotes_status_published_at", "status", "published_at"),
        Index("ix_quotes_content_type_status", "content_type", "status"),
        Index("ix_quotes_fingerprint", "fingerprint"),
        Index("ix_quotes_author_name", "author_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    # Optional identifier from an import file (stable across re-imports and schedules).
    external_id: Mapped[str | None] = mapped_column(String(100), unique=True, nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    content_type: Mapped[str] = mapped_column(String(20), default="attributed", nullable=False)
    language: Mapped[str] = mapped_column(String(12), default="en", nullable=False)
    author_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    author_designation: Mapped[str] = mapped_column(String(20), default="unknown", nullable=False)
    # Free-text attribution detail, e.g. "from a 1963 speech" or "translated by …".
    attribution: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    source_title: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    source_date: Mapped[str] = mapped_column(String(20), default="", nullable=False)
    editorial_notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    verification_status: Mapped[str] = mapped_column(
        String(20), default="unverified", nullable=False
    )
    verification_notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    rights_status: Mapped[str] = mapped_column(
        String(30), default="not_established", nullable=False
    )
    reviewer_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    approval_status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    # Publishing controls.
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    daily_eligible: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    allow_social: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    allow_downloads: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Individual quote pages are noindex unless an editor deliberately approves one.
    indexable: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reflection: Mapped[str] = mapped_column(Text, default="", nullable=False)
    journal_prompt: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # Optional designed image (a Media Library asset) and its alt text.
    image_id: Mapped[int | None] = mapped_column(
        ForeignKey("media_assets.id", ondelete="SET NULL"), nullable=True
    )
    image_alt: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    # Optional audio (affirmations): a site path or https URL, with a transcript.
    audio_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    audio_transcript: Mapped[str] = mapped_column(Text, default="", nullable=False)
    social_caption: Mapped[str] = mapped_column(Text, default="", nullable=False)
    hashtags: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    # Duplicate detection (see services/quotes/text.py).
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    normalized_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    simhash: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    first_published_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    content_modified_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    lock_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    # Changes to a published or scheduled quote proposed by someone without approval rights.
    # The live columns keep the last approved version until an approver applies them.
    pending_changes: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    pending_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    pending_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    terms = relationship("QuoteTerm", secondary=quote_term_links, lazy="selectin")
    tags = relationship("Tag", secondary=quote_tags, lazy="selectin")
    image = relationship("MediaAsset", lazy="joined")
    reviewer = relationship("User", foreign_keys=[reviewer_id], lazy="joined")


class QuoteRevision(db.Model):
    __tablename__ = "quote_revisions"
    __table_args__ = (UniqueConstraint("quote_id", "version", name="uq_quote_revisions_version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    quote_id: Mapped[int] = mapped_column(
        ForeignKey("quotes.id", ondelete="CASCADE"), index=True, nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    note: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    created_by = relationship("User", lazy="joined")


class CollectionQuote(db.Model):
    """A quote referenced by a quote collection (``source``: ``block`` for a ``quote_list``
    block in the collection, ``extracted`` for a quote found in its numbered lists)."""

    __tablename__ = "collection_quotes"
    __table_args__ = (
        UniqueConstraint("collection_id", "quote_id", name="uq_collection_quotes_pair"),
        CheckConstraint("source IN ('block', 'extracted')", name="source_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    collection_id: Mapped[int] = mapped_column(
        ForeignKey("articles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    quote_id: Mapped[int] = mapped_column(
        ForeignKey("quotes.id", ondelete="CASCADE"), index=True, nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    source: Mapped[str] = mapped_column(String(20), default="block", nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)


class QuoteLink(db.Model):
    """A recommended resource for a quote, a collection or a quote category."""

    __tablename__ = "quote_links"
    __table_args__ = (
        CheckConstraint(f"owner_type IN {LINK_OWNER_TYPES}", name="owner_type_valid"),
        CheckConstraint(f"target_type IN {LINK_TARGET_TYPES}", name="target_type_valid"),
        UniqueConstraint(
            "owner_type", "owner_id", "target_type", "target_id", name="uq_quote_links_target"
        ),
        Index("ix_quote_links_owner", "owner_type", "owner_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_type: Mapped[str] = mapped_column(String(20), nullable=False)
    owner_id: Mapped[int] = mapped_column(Integer, nullable=False)
    target_type: Mapped[str] = mapped_column(String(20), nullable=False)
    target_id: Mapped[int] = mapped_column(Integer, nullable=False)
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    label: Mapped[str] = mapped_column(String(120), default="", nullable=False)


class DailyQuote(db.Model):
    __tablename__ = "daily_quotes"
    __table_args__ = (
        CheckConstraint(f"kind IN {DAILY_KINDS}", name="kind_valid"),
        UniqueConstraint("kind", "day", name="uq_daily_quotes_kind_day"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    day: Mapped[date] = mapped_column(Date, nullable=False)
    quote_id: Mapped[int] = mapped_column(
        ForeignKey("quotes.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    note: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    quote = relationship("Quote", lazy="joined")


class QuoteSave(db.Model):
    __tablename__ = "quote_saves"
    __table_args__ = (UniqueConstraint("customer_id", "quote_id", name="uq_quote_saves_pair"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), index=True, nullable=False
    )
    quote_id: Mapped[int] = mapped_column(
        ForeignKey("quotes.id", ondelete="CASCADE"), index=True, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    quote = relationship("Quote", lazy="joined")


class QuoteBoard(db.Model):
    """A private personal board (never public)."""

    __tablename__ = "quote_boards"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    items: Mapped[list[QuoteBoardItem]] = relationship(
        cascade="all, delete-orphan", order_by="QuoteBoardItem.position", lazy="selectin"
    )


class QuoteBoardItem(db.Model):
    __tablename__ = "quote_board_items"
    __table_args__ = (UniqueConstraint("board_id", "quote_id", name="uq_quote_board_items_pair"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    board_id: Mapped[int] = mapped_column(
        ForeignKey("quote_boards.id", ondelete="CASCADE"), index=True, nullable=False
    )
    quote_id: Mapped[int] = mapped_column(
        ForeignKey("quotes.id", ondelete="CASCADE"), index=True, nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    quote = relationship("Quote", lazy="joined")


class QuoteImageTemplate(TimestampMixin, db.Model):
    """A saved Image Studio design (built-in presets live in code and are read-only)."""

    __tablename__ = "quote_image_templates"
    __table_args__ = (CheckConstraint(f"status IN {TEMPLATE_STATUSES}", name="status_valid"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    base_preset: Mapped[str] = mapped_column(String(40), default="classic", nullable=False)
    settings: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class QuoteImageJob(db.Model):
    __tablename__ = "quote_image_jobs"
    __table_args__ = (
        CheckConstraint(f"status IN {JOB_STATUSES}", name="status_valid"),
        Index("ix_quote_image_jobs_status", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", nullable=False)
    template_name: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    # The exact design and options used (a snapshot: later template edits never change
    # what a job produces, so retries are identical).
    design: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    options: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    done: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    bytes_written: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    error: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    created_by = relationship("User", lazy="joined")


class QuoteImageJobItem(db.Model):
    __tablename__ = "quote_image_job_items"
    __table_args__ = (
        CheckConstraint(f"status IN {JOB_ITEM_STATUSES}", name="status_valid"),
        UniqueConstraint("job_id", "quote_id", "size_key", name="uq_quote_image_job_items"),
        Index("ix_quote_image_job_items_job_status", "job_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("quote_image_jobs.id", ondelete="CASCADE"), nullable=False
    )
    quote_id: Mapped[int | None] = mapped_column(
        ForeignKey("quotes.id", ondelete="SET NULL"), nullable=True
    )
    size_key: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    media_asset_id: Mapped[int | None] = mapped_column(
        ForeignKey("media_assets.id", ondelete="SET NULL"), nullable=True
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    warnings: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    # Background worker lease: the claiming worker and when its claim lapses (a worker that
    # dies mid-render leaves an expired lease, and the item is queued again).
    lease_owner: Mapped[str | None] = mapped_column(String(80), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    next_attempt_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    bytes_written: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    quote = relationship("Quote", lazy="joined")


class QuoteImage(db.Model):
    """A generated graphic of a quote, stored in the Media Library (counts as a usage,
    so the unused-media report never lists it)."""

    __tablename__ = "quote_images"
    __table_args__ = (UniqueConstraint("quote_id", "media_asset_id", name="uq_quote_images_pair"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    quote_id: Mapped[int] = mapped_column(
        ForeignKey("quotes.id", ondelete="CASCADE"), index=True, nullable=False
    )
    media_asset_id: Mapped[int] = mapped_column(
        ForeignKey("media_assets.id", ondelete="CASCADE"), index=True, nullable=False
    )
    size_key: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    width: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    height: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    template_name: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    job_id: Mapped[int | None] = mapped_column(
        ForeignKey("quote_image_jobs.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    # Set when the Quotes Studio took this graphic out of public storage because the quote
    # stopped allowing distribution; cleared when it is reinstated. Only graphics the Studio
    # withheld are ever reinstated automatically.
    withheld_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    withheld_reason: Mapped[str] = mapped_column(String(200), default="", nullable=False)

    media_asset = relationship("MediaAsset", lazy="joined")
    quote = relationship("Quote", lazy="select")


class QuoteEventDaily(db.Model):
    """Anonymous daily interaction counts (no visitor, session or account identifiers).

    ``quote_id`` / ``collection_id`` are 0 when not applicable (plain integers, no foreign
    keys: counts survive a deleted quote). A share event is a click on a share button, never
    a confirmed share.
    """

    __tablename__ = "quote_events_daily"
    __table_args__ = (
        CheckConstraint(f"event IN {QUOTE_EVENTS}", name="event_valid"),
        UniqueConstraint("day", "event", "quote_id", "collection_id", name="uq_quote_events"),
        Index("ix_quote_events_daily_quote", "quote_id", "day"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    event: Mapped[str] = mapped_column(String(30), nullable=False)
    quote_id: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    collection_id: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class QuoteSocialDraft(db.Model):
    __tablename__ = "quote_social_drafts"
    __table_args__ = (
        CheckConstraint(f"status IN {SOCIAL_DRAFT_STATUSES}", name="status_valid"),
        CheckConstraint("platform IN ('pinterest', 'instagram')", name="platform_valid"),
        Index("ix_quote_social_drafts_status_planned", "status", "planned_for"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    quote_id: Mapped[int] = mapped_column(
        ForeignKey("quotes.id", ondelete="CASCADE"), index=True, nullable=False
    )
    platform: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)
    media_asset_id: Mapped[int | None] = mapped_column(
        ForeignKey("media_assets.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    caption: Mapped[str] = mapped_column(Text, default="", nullable=False)
    hashtags: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    campaign: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    planned_for: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    social_post_id: Mapped[int | None] = mapped_column(
        ForeignKey("social_posts.id", ondelete="SET NULL"), nullable=True
    )
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    quote = relationship("Quote", lazy="joined")
    media_asset = relationship("MediaAsset", lazy="joined")
