"""Recommended resources for quotes, collections and quote categories.

Recommendations only *link* to published pages (articles, collections, shop products,
programmes, learning paths). Nothing about prices, files or access is exposed: a paid
resource is shown exactly as its public shop page would show it, and following the link
never grants anything. Unpublished or archived targets are silently left out.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from ...extensions import db
from ...models import Article, Course, LearningPath, MediaAsset, Product, QuoteLink

TYPE_LABELS = {
    "article": "Article",
    "collection": "Quote collection",
    "product": "Resource",
    "course": "Programme",
    "learning_path": "Learning path",
}


def target_exists(target_type: str, target_id: int) -> bool:
    model = {
        "article": Article,
        "collection": Article,
        "product": Product,
        "course": Course,
        "learning_path": LearningPath,
    }.get(target_type)
    if model is None:
        return False
    row = db.session.get(model, target_id)
    if row is None:
        return False
    if target_type == "article":
        return row.content_type != "quotes"
    if target_type == "collection":
        return row.content_type == "quotes"
    return True


def _image(media_id: int | None) -> dict[str, Any] | None:
    if not media_id:
        return None
    asset = db.session.get(MediaAsset, media_id)
    if asset is None or asset.visibility != "public" or asset.status == "archived":
        return None
    return asset.as_image()


def public_card(target_type: str, target_id: int, label: str = "") -> dict[str, Any] | None:
    """A published target as a small card, or None when it isn't public."""
    if target_type in ("article", "collection"):
        a = db.session.get(Article, target_id)
        if a is None or a.status != "published":
            return None
        if (target_type == "collection") != (a.content_type == "quotes"):
            return None
        path = f"/quotes/{a.slug}" if a.content_type == "quotes" else f"/articles/{a.slug}"
        return _card(target_type, a.title, a.excerpt, path, _image(a.featured_image_id), label)
    if target_type == "product":
        p = db.session.get(Product, target_id)
        if p is None or p.status != "published" or not p.published_snapshot:
            return None
        doc = p.published_snapshot
        return _card(
            "product",
            doc.get("title") or p.title,
            doc.get("short_description") or "",
            f"/shop/{p.published_slug}",
            _image(doc.get("cover_media_id")),
            label,
            extra={"format": doc.get("format_label") or ""},
        )
    if target_type == "course":
        c = db.session.get(Course, target_id)
        if c is None or c.status != "published":
            return None
        return _card(
            "course", c.title, c.summary, f"/courses/{c.slug}", _image(c.cover_media_id), label
        )
    if target_type == "learning_path":
        lp = db.session.get(LearningPath, target_id)
        if lp is None or lp.status != "published":
            return None
        return _card(
            "learning_path",
            lp.title,
            lp.summary,
            f"/learning-paths/{lp.slug}",
            _image(lp.thumbnail_media_id or lp.cover_media_id),
            label,
        )
    return None


def _card(kind, title, text, path, image, label, extra=None) -> dict[str, Any]:
    return {
        "type": kind,
        "type_label": TYPE_LABELS[kind],
        "title": title,
        "excerpt": (text or "")[:240],
        "path": path,
        "image": image,
        "label": label or None,
        **(extra or {}),
    }


def public_links(owner_type: str, owner_id: int, limit: int = 4) -> list[dict[str, Any]]:
    out = []
    for link in db.session.scalars(
        select(QuoteLink)
        .where(QuoteLink.owner_type == owner_type, QuoteLink.owner_id == owner_id)
        .order_by(QuoteLink.position)
    ):
        card = public_card(link.target_type, link.target_id, link.label)
        if card:
            out.append(card)
        if len(out) >= limit:
            break
    return out


def search_targets(target_type: str, q: str, limit: int = 20) -> list[dict[str, Any]]:
    """Admin picker: targets of one type matching ``q`` (any status, labelled)."""
    like = f"%{q.strip()[:100]}%"
    rows: list[dict[str, Any]] = []
    if target_type in ("article", "collection"):
        stmt = select(Article).where(
            Article.title.ilike(like),
            (Article.content_type == "quotes")
            if target_type == "collection"
            else (Article.content_type != "quotes"),
        )
        for a in db.session.scalars(stmt.order_by(Article.updated_at.desc()).limit(limit)):
            rows.append({"id": a.id, "title": a.title, "status": a.status})
    elif target_type == "product":
        for p in db.session.scalars(
            select(Product).where(Product.title.ilike(like)).order_by(Product.title).limit(limit)
        ):
            rows.append({"id": p.id, "title": p.title, "status": p.status})
    elif target_type == "course":
        for c in db.session.scalars(
            select(Course).where(Course.title.ilike(like)).order_by(Course.title).limit(limit)
        ):
            rows.append({"id": c.id, "title": c.title, "status": c.status})
    elif target_type == "learning_path":
        for lp in db.session.scalars(
            select(LearningPath)
            .where(LearningPath.title.ilike(like))
            .order_by(LearningPath.title)
            .limit(limit)
        ):
            rows.append({"id": lp.id, "title": lp.title, "status": lp.status})
    return rows


def describe(links: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Admin view of stored links: titles and statuses."""
    out = []
    for link in links:
        model = {
            "article": Article,
            "collection": Article,
            "product": Product,
            "course": Course,
            "learning_path": LearningPath,
        }[link["target_type"]]
        found = db.session.get(model, link["target_id"])
        out.append(
            {
                **link,
                "title": getattr(found, "title", "(deleted)"),
                "status": getattr(found, "status", "missing"),
            }
        )
    return out
