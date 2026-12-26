"""Content imports: one row per uploaded package, from preview to commit (or cancel/undo)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..extensions import db
from .types import JSONType, UTCDateTime, utcnow

IMPORT_KINDS = (
    "article",
    "programme",
    "product",
    "quotes",
    "newsletter",
    "page",
    "learning_path",
    "quote_library",
    "daily_schedule",
)
IMPORT_STATUSES = ("previewed", "committed", "cancelled", "undone", "failed", "expired")


class ContentImport(db.Model):
    """An import of a content package.

    The raw package is staged in private storage between preview and commit (``staged_key``)
    and re-read at commit, so what is saved is exactly what was validated — never data
    echoed back by the browser. ``records`` lists what the commit created, with the
    version stamp each had, so an undo only removes records nobody has changed since.
    """

    __tablename__ = "content_imports"
    __table_args__ = (
        CheckConstraint(f"kind IN {IMPORT_KINDS}", name="kind_valid"),
        CheckConstraint(f"status IN {IMPORT_STATUSES}", name="status_valid"),
        CheckConstraint("size_bytes >= 0", name="size_non_negative"),
        Index("ix_content_imports_created_by_id", "created_by_id"),
        Index("ix_content_imports_checksum", "checksum"),
        Index("ix_content_imports_status", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="previewed", nullable=False)
    source_name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    source_format: Mapped[str] = mapped_column(String(20), default="markdown", nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    staged_key: Mapped[str | None] = mapped_column(String(400), nullable=True)
    # Preview: items (title, slug, errors, warnings, block outline) and package warnings.
    preview: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    # Commit: [{"type": "article", "id": 1, "slug": "...", "stamp": "..."}].
    records: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    error: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    committed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    undone_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    created_by = relationship("User", foreign_keys=[created_by_id], lazy="joined")


SAMPLE_SCAN_STATUSES = ("not_configured", "pending", "clean", "infected", "error")


class ProductSample(db.Model):
    """A free, public sample of a product (an excerpt PDF, a sample chapter, an audio clip).

    Deliberately separate from ``ProductFile``: samples are never part of a purchase or an
    entitlement, and paid files are never served by the public sample address. Stored in
    private storage under ``samples/`` and streamed only while the product is published.
    """

    __tablename__ = "product_samples"
    __table_args__ = (
        CheckConstraint(f"scan_status IN {SAMPLE_SCAN_STATUSES}", name="scan_status_valid"),
        Index("ix_product_samples_product", "product_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(300), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    file_format: Mapped[str] = mapped_column(String(10), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    scan_status: Mapped[str] = mapped_column(String(20), default="not_configured", nullable=False)
    scanned_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    @property
    def deliverable(self) -> bool:
        return self.scan_status in ("not_configured", "clean")
