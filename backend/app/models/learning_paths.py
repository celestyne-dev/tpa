"""Learning paths and saved content templates (Publishing Studio phase 2).

A learning path is an ordered selection of existing programmes (courses of any format).
It only *references* courses: lessons, progress, certificates, enrolments and access stay
with each course. Path progress is derived from the learner's course enrolments; the only
learner record a path adds is ``LearningPathEnrollment`` ("I started this path"), which
never grants access to anything.

A content template is a reusable, editable structure stored as a Publishing Studio
package (the same formats the importers read). Using a template runs the normal importer,
so the result is always a new draft created through the existing services.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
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

PATH_STATUSES = ("draft", "scheduled", "published", "archived")
PATH_ORDER_MODES = ("recommended", "sequential")
PATH_LEVELS = ("beginner", "intermediate", "advanced", "all_levels")

TEMPLATE_TYPES = (
    "article",
    "quotes",
    "affirmations",
    "course",
    "masterclass",
    "workshop",
    "series",
    "challenge",
    "guided_programme",
    "learning_path",
    "product",
    "newsletter",
    "page",
)
TEMPLATE_VISIBILITY = ("private", "shared")
TEMPLATE_STATUSES = ("active", "archived")

learning_path_topics = Table(
    "learning_path_topics",
    db.metadata,
    Column(
        "path_id", Integer, ForeignKey("learning_paths.id", ondelete="CASCADE"), primary_key=True
    ),
    Column("topic_id", Integer, ForeignKey("topics.id", ondelete="RESTRICT"), primary_key=True),
)


class LearningPath(TimestampMixin, db.Model):
    __tablename__ = "learning_paths"
    __table_args__ = (
        CheckConstraint(f"status IN {PATH_STATUSES}", name="status_valid"),
        CheckConstraint(f"order_mode IN {PATH_ORDER_MODES}", name="order_mode_valid"),
        CheckConstraint(f"level IN {PATH_LEVELS}", name="level_valid"),
        CheckConstraint(
            "estimated_minutes IS NULL OR estimated_minutes > 0", name="estimated_minutes_positive"
        ),
        Index("ix_learning_paths_status_featured", "status", "is_featured"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    subtitle: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    summary: Mapped[str] = mapped_column(String(400), default="", nullable=False)
    description: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONType, default=list, nullable=False
    )
    introduction: Mapped[str] = mapped_column(Text, default="", nullable=False)
    completion_guidance: Mapped[str] = mapped_column(Text, default="", nullable=False)
    objectives: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    skills: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    audience: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    # Optional stages: [{"key": "foundations", "title": "…", "description": "…"}]
    stages: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    level: Mapped[str] = mapped_column(String(20), default="all_levels", nullable=False)
    order_mode: Mapped[str] = mapped_column(String(20), default="recommended", nullable=False)
    estimated_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("course_categories.id", ondelete="SET NULL"), index=True, nullable=True
    )
    author_id: Mapped[int | None] = mapped_column(
        ForeignKey("authors.id", ondelete="RESTRICT"), index=True, nullable=True
    )
    cover_media_id: Mapped[int | None] = mapped_column(
        ForeignKey("media_assets.id", ondelete="RESTRICT"), nullable=True
    )
    thumbnail_media_id: Mapped[int | None] = mapped_column(
        ForeignKey("media_assets.id", ondelete="SET NULL"), nullable=True
    )
    social_image_id: Mapped[int | None] = mapped_column(
        ForeignKey("media_assets.id", ondelete="SET NULL"), nullable=True
    )
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    seo_title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    meta_description: Mapped[str | None] = mapped_column(String(320), nullable=True)
    noindex: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    first_published_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    lock_version: Mapped[int] = mapped_column(default=1, nullable=False)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    category = relationship("CourseCategory", lazy="joined")
    author = relationship("Author", lazy="joined")
    topics = relationship("Topic", secondary=learning_path_topics, lazy="selectin")
    items: Mapped[list[LearningPathItem]] = relationship(
        back_populates="path",
        cascade="all, delete-orphan",
        order_by="LearningPathItem.position",
        lazy="selectin",
    )


class LearningPathItem(db.Model):
    """One programme in a path. RESTRICT on the course: a course used by a path can't be
    hard-deleted; archiving it keeps the reference (shown as unavailable)."""

    __tablename__ = "learning_path_items"
    __table_args__ = (
        UniqueConstraint("path_id", "course_id", name="uq_learning_path_items_course"),
        UniqueConstraint("path_id", "position", name="uq_learning_path_items_position"),
        Index("ix_learning_path_items_course", "course_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    path_id: Mapped[int] = mapped_column(
        ForeignKey("learning_paths.id", ondelete="CASCADE"), nullable=False
    )
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="RESTRICT"), nullable=False
    )
    position: Mapped[int] = mapped_column(nullable=False)
    stage_key: Mapped[str | None] = mapped_column(String(60), nullable=True)
    required: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    note: Mapped[str] = mapped_column(String(500), default="", nullable=False)

    path: Mapped[LearningPath] = relationship(back_populates="items")
    course = relationship("Course", lazy="joined")


class LearningPathEnrollment(db.Model):
    """A learner started a path. Grants nothing: course access is decided per course."""

    __tablename__ = "learning_path_enrollments"
    __table_args__ = (
        UniqueConstraint("customer_id", "path_id", name="uq_learning_path_enrollments_learner"),
        Index("ix_learning_path_enrollments_path", "path_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), nullable=False
    )
    path_id: Mapped[int] = mapped_column(
        ForeignKey("learning_paths.id", ondelete="CASCADE"), nullable=False
    )
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    # First time every required programme was complete (kept if the curriculum changes).
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_viewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    path: Mapped[LearningPath] = relationship(lazy="joined")


class ContentTemplate(TimestampMixin, db.Model):
    """A saved, reusable structure. ``package`` is a Publishing Studio package (text
    files by path); it never contains customer, learner, order or private-file data."""

    __tablename__ = "content_templates"
    __table_args__ = (
        CheckConstraint(f"content_type IN {TEMPLATE_TYPES}", name="content_type_valid"),
        CheckConstraint(f"visibility IN {TEMPLATE_VISIBILITY}", name="visibility_valid"),
        CheckConstraint(f"status IN {TEMPLATE_STATUSES}", name="status_valid"),
        Index("ix_content_templates_type_status", "content_type", "status"),
        Index("ix_content_templates_owner", "owner_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(String(600), default="", nullable=False)
    content_type: Mapped[str] = mapped_column(String(30), nullable=False)
    folder: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    package: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    visibility: Mapped[str] = mapped_column(String(10), default="private", nullable=False)
    status: Mapped[str] = mapped_column(String(10), default="active", nullable=False)
    version: Mapped[int] = mapped_column(default=1, nullable=False)
    thumbnail_media_id: Mapped[int | None] = mapped_column(
        ForeignKey("media_assets.id", ondelete="SET NULL"), nullable=True
    )
    source_type: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    source_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    archived_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    owner = relationship("User", foreign_keys=[owner_id], lazy="joined")
