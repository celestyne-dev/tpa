"""Publishing Studio tools: bulk media metadata, duplicate media report, publishing calendar.

- Bulk metadata applies the same changes (category, credit, caption, alt text, title) to
  several images through ``media_admin.update_metadata`` — same validation and audit as
  editing one image; each image in its own savepoint with per-item results.
- The duplicate report groups assets sharing a checksum, or an original file name and size.
  It only reports: nothing is merged, archived or deleted.
- The calendar lists scheduled and recently published articles, quote collections, courses,
  pages and newsletters in a date range, read-only (scheduling stays in each editor).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select

from ..auth.permissions import Permission as P
from ..auth.rbac import effective_permissions
from ..extensions import db
from ..models import Article, Campaign, Course, MediaAsset, Page, User
from ..utils.errors import APIError, ValidationError
from . import audit_service
from .admin import media_admin

BULK_FIELDS = ("category", "credit", "caption", "alt_text", "title")
MAX_BULK = 100


def bulk_media_update(data: dict[str, Any], actor: User) -> dict[str, Any]:
    ids = data.get("ids")
    if not isinstance(ids, list) or not ids or len(ids) > MAX_BULK:
        raise ValidationError(f"Choose between 1 and {MAX_BULK} images.")
    if not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
        raise ValidationError("Image ids must be numbers.")
    changes = data.get("changes")
    if not isinstance(changes, dict) or not changes:
        raise ValidationError("Choose at least one field to change.")
    unknown = set(changes) - set(BULK_FIELDS)
    if unknown:
        raise ValidationError(
            "These fields can't be changed in bulk: " + ", ".join(sorted(unknown)) + "."
        )
    media_admin.clean_metadata(changes)  # validate once before touching anything
    results = []
    written = media_admin.Written()
    for media_id in dict.fromkeys(ids):
        asset = db.session.get(MediaAsset, media_id)
        if asset is None:
            results.append({"id": media_id, "ok": False, "message": "Not found."})
            continue
        savepoint = db.session.begin_nested()
        try:
            media_admin.update_metadata(asset, dict(changes), actor, written)
            db.session.flush()
            savepoint.commit()
            results.append({"id": media_id, "ok": True, "title": asset.title or asset.filename})
        except APIError as exc:
            savepoint.rollback()
            results.append({"id": media_id, "ok": False, "message": exc.message})
    audit_service.record(
        "media.bulk_updated",
        "media",
        None,
        actor=actor,
        details={"fields": sorted(changes), "updated": sum(r["ok"] for r in results)},
    )
    db.session.commit()
    return {"items": results, "updated": sum(1 for r in results if r["ok"])}


def duplicate_media() -> dict[str, Any]:
    def summary(asset: MediaAsset) -> dict[str, Any]:
        return {
            "id": asset.id,
            "title": asset.title or asset.filename,
            "status": asset.status,
            "size_bytes": asset.size_bytes,
            "original_filename": asset.original_filename,
            "usage_count": len(media_admin.usages_for(asset)),
            "created_at": asset.created_at.isoformat() if asset.created_at else None,
        }

    groups = []
    checksums = db.session.scalars(
        select(MediaAsset.checksum)
        .where(MediaAsset.checksum.is_not(None))
        .group_by(MediaAsset.checksum)
        .having(func.count() > 1)
    ).all()
    seen: set[int] = set()
    for checksum in checksums:
        assets = db.session.scalars(
            select(MediaAsset).where(MediaAsset.checksum == checksum).order_by(MediaAsset.id)
        ).all()
        seen.update(a.id for a in assets)
        groups.append({"reason": "identical file", "items": [summary(a) for a in assets]})
    names = db.session.execute(
        select(MediaAsset.original_filename, MediaAsset.original_size)
        .where(MediaAsset.original_filename.is_not(None), MediaAsset.original_size.is_not(None))
        .group_by(MediaAsset.original_filename, MediaAsset.original_size)
        .having(func.count() > 1)
    ).all()
    for name, size in names:
        assets = [
            a
            for a in db.session.scalars(
                select(MediaAsset)
                .where(MediaAsset.original_filename == name, MediaAsset.original_size == size)
                .order_by(MediaAsset.id)
            )
            if a.id not in seen
        ]
        if len(assets) > 1:
            groups.append(
                {"reason": "same file name and size", "items": [summary(a) for a in assets]}
            )
    unused = sum(
        1
        for a in db.session.scalars(select(MediaAsset).where(MediaAsset.status == "active"))
        if not media_admin.usages_for(a)
    )
    return {"groups": groups, "unused_active": unused}


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def calendar(actor: User, start: datetime | None, days: int = 42) -> dict[str, Any]:
    start = (start or datetime.now(UTC) - timedelta(days=7)).astimezone(UTC)
    end = start + timedelta(days=max(1, min(days, 120)))
    perms = effective_permissions(actor)
    items: list[dict[str, Any]] = []

    def in_range(column):
        return (column >= start) & (column < end)

    if perms & {P.ARTICLES_VIEW.value, P.ARTICLES_EDIT_ANY.value, P.ARTICLES_CREATE.value}:
        for a in db.session.scalars(
            select(Article).where(
                Article.status.in_(("scheduled", "published")), in_range(Article.published_at)
            )
        ):
            kind = "quotes" if a.content_type == "quotes" else "article"
            base = "/admin/quotes" if kind == "quotes" else "/admin/articles"
            items.append(
                {
                    "type": kind,
                    "id": a.id,
                    "title": a.title,
                    "status": a.status,
                    "at": _iso(a.published_at),
                    "link": f"{base}/{a.id}/edit",
                }
            )
    if P.COURSES_VIEW.value in perms:
        for c in db.session.scalars(
            select(Course).where(
                Course.status.in_(("scheduled", "published")), in_range(Course.published_at)
            )
        ):
            items.append(
                {
                    "type": "course",
                    "id": c.id,
                    "title": c.title,
                    "status": c.status,
                    "at": _iso(c.published_at),
                    "link": f"/admin/courses/{c.id}",
                }
            )
    if P.PAGES_VIEW.value in perms:
        for p in db.session.scalars(
            select(Page).where(
                or_(in_range(Page.scheduled_at), in_range(Page.published_at)),
            )
        ):
            at = (
                p.scheduled_at
                if p.scheduled_at and start <= _aware(p.scheduled_at) < end
                else p.published_at
            )
            items.append(
                {
                    "type": "page",
                    "id": p.id,
                    "title": p.title,
                    "status": "scheduled" if p.scheduled_at else p.status,
                    "at": _iso(at),
                    "link": f"/admin/pages/{p.id}",
                }
            )
    if P.NEWSLETTERS_VIEW.value in perms:
        for n in db.session.scalars(select(Campaign).where(in_range(Campaign.scheduled_at))):
            items.append(
                {
                    "type": "newsletter",
                    "id": n.id,
                    "title": n.name,
                    "status": n.status,
                    "at": _iso(n.scheduled_at),
                    "link": f"/admin/newsletters/{n.id}",
                }
            )
    if perms & {P.ARTICLES_VIEW.value, P.ARTICLES_EDIT_ANY.value, P.ARTICLES_CREATE.value}:
        _quote_items(items, start, end)
    items.sort(key=lambda i: i["at"] or "")
    return {"from": start.isoformat(), "to": end.isoformat(), "items": items}


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _quote_items(items: list[dict[str, Any]], start: datetime, end: datetime) -> None:
    """Quotes Studio: scheduled quotes, daily content (shown at the start of its day in the
    publication timezone) and planned social drafts."""
    from ..models import DailyQuote, Quote, QuoteSocialDraft
    from .quotes.daily import day_window

    for q in db.session.scalars(
        select(Quote).where(
            Quote.status.in_(("scheduled", "published")),
            Quote.published_at >= start,
            Quote.published_at < end,
        )
    ):
        items.append(
            {
                "type": "quote",
                "id": q.id,
                "title": q.text[:80],
                "status": q.status,
                "at": _iso(q.published_at),
                "link": f"/admin/quotes-studio/quotes/{q.id}",
            }
        )
    for d in db.session.scalars(
        select(DailyQuote).where(
            DailyQuote.day >= (start - timedelta(days=1)).date(),
            DailyQuote.day <= end.date(),
        )
    ):
        at = day_window(d.day)[0]
        if not start <= at < end:
            continue
        items.append(
            {
                "type": f"daily_{d.kind}",
                "id": d.id,
                "title": d.quote.text[:80],
                "status": "scheduled" if d.quote.status == "published" else d.quote.status,
                "at": _iso(at),
                "link": "/admin/quotes-studio/daily",
            }
        )
    for sd in db.session.scalars(
        select(QuoteSocialDraft).where(
            QuoteSocialDraft.status == "draft",
            QuoteSocialDraft.planned_for >= start,
            QuoteSocialDraft.planned_for < end,
        )
    ):
        items.append(
            {
                "type": "social_draft",
                "id": sd.id,
                "title": f"{sd.platform.title()}: {sd.quote.text[:70] if sd.quote else ''}",
                "status": "draft",
                "at": _iso(sd.planned_for),
                "link": f"/admin/quotes-studio/quotes/{sd.quote_id}",
            }
        )
