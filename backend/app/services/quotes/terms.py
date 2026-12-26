"""Quote categories, emotional themes and affirmation categories (Quotes Studio).

Independent of editorial topics, optionally linked to them. Managing them needs
``topics.manage``; approving a landing page for search indexing needs ``seo.manage``.
A landing page is indexable only when it is active, approved, not noindex and has at
least one published quote — empty categories are never indexed or listed in the sitemap.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select

from ...data import quote_terms as seeds
from ...extensions import db
from ...models import Article, CollectionQuote, MediaAsset, Quote, QuoteTerm, Topic, User
from ...models.quotes import TERM_KINDS, quote_term_links
from ...utils.errors import NotFoundError, ValidationError
from ...utils.validation import SLUG_RE, plain_text_problem, slugify
from .. import audit_service
from ..publication_service import record_public_change
from ..serializers import iso
from .library import require

KIND_LABELS = {
    "category": "Quote category",
    "emotion": "Emotional theme",
    "affirmation": "Affirmation category",
}
# Public paths (collision-safe: /quotes/<slug> stays for collections).
PUBLIC_PREFIX = {
    "category": "/quotes/topics/",
    "emotion": "/quotes/emotions/",
    "affirmation": "/affirmations/",
}
RESERVED = {"page", "topics", "emotions", "q", "search", "saved", "all", "random", "daily"}


def ensure_defaults() -> int:
    """Add missing initial terms (never changes or re-adds edited/archived ones)."""
    existing = {(k, s) for k, s in db.session.execute(select(QuoteTerm.kind, QuoteTerm.slug))}
    added = 0
    for kind, slug, name, position in seeds.defaults():
        if (kind, slug) in existing:
            continue
        db.session.add(QuoteTerm(kind=kind, slug=slug, name=name, position=position))
        added += 1
    db.session.flush()
    return added


def published_counts(kind: str | None = None) -> dict[int, int]:
    from .library import live_condition

    stmt = (
        select(quote_term_links.c.term_id, func.count())
        .join(Quote, Quote.id == quote_term_links.c.quote_id)
        .where(live_condition())
        .group_by(quote_term_links.c.term_id)
    )
    if kind:
        stmt = stmt.join(QuoteTerm, QuoteTerm.id == quote_term_links.c.term_id).where(
            QuoteTerm.kind == kind
        )
    return dict(db.session.execute(stmt).all())


def collection_counts() -> dict[int, int]:
    """Published collections that contain at least one quote of each term."""
    rows = db.session.execute(
        select(quote_term_links.c.term_id, func.count(func.distinct(CollectionQuote.collection_id)))
        .join(CollectionQuote, CollectionQuote.quote_id == quote_term_links.c.quote_id)
        .join(Article, Article.id == CollectionQuote.collection_id)
        .where(Article.status == "published")
        .group_by(quote_term_links.c.term_id)
    )
    return dict(rows.all())


def is_indexable(term: QuoteTerm, count: int | None = None) -> bool:
    if count is None:
        count = published_counts().get(term.id, 0)
    return bool(
        term.status == "active"
        and term.index_approved
        and not term.noindex
        and not term.canonical_url
        and count > 0
    )


def path_of(term: QuoteTerm) -> str:
    return PUBLIC_PREFIX[term.kind] + term.slug


def admin_dict(term: QuoteTerm, counts=None, collections=None) -> dict[str, Any]:
    counts = counts if counts is not None else published_counts()
    collections = collections if collections is not None else collection_counts()
    total = db.session.scalar(
        select(func.count())
        .select_from(quote_term_links)
        .where(quote_term_links.c.term_id == term.id)
    )
    return {
        "id": term.id,
        "kind": term.kind,
        "kind_label": KIND_LABELS[term.kind],
        "slug": term.slug,
        "name": term.name,
        "description": term.description,
        "introduction": term.introduction,
        "image_id": term.image_id,
        "image": term.image.as_image() if term.image else None,
        "position": term.position,
        "is_featured": term.is_featured,
        "status": term.status,
        "seo_title": term.seo_title,
        "seo_description": term.seo_description,
        "canonical_url": term.canonical_url,
        "noindex": term.noindex,
        "index_approved": term.index_approved,
        "approved_at": iso(term.approved_at),
        "topic_ids": [t.id for t in term.topics],
        "topics": [{"id": t.id, "name": t.name, "slug": t.slug} for t in term.topics],
        "published_quotes": counts.get(term.id, 0),
        "all_quotes": total or 0,
        "collections": collections.get(term.id, 0),
        "indexable": is_indexable(term, counts.get(term.id, 0)),
        "path": path_of(term),
        "updated_at": iso(term.updated_at),
    }


def list_terms(kind: str | None = None, include_archived: bool = True) -> list[dict[str, Any]]:
    stmt = select(QuoteTerm)
    if kind:
        if kind not in TERM_KINDS:
            raise ValidationError("Unknown kind.")
        stmt = stmt.where(QuoteTerm.kind == kind)
    if not include_archived:
        stmt = stmt.where(QuoteTerm.status == "active")
    counts, collections = published_counts(), collection_counts()
    return [
        admin_dict(t, counts, collections)
        for t in db.session.scalars(
            stmt.order_by(QuoteTerm.kind, QuoteTerm.position, QuoteTerm.name)
        )
    ]


def get_term(term_id: int) -> QuoteTerm:
    term = db.session.get(QuoteTerm, term_id)
    if term is None:
        raise NotFoundError("Category not found.")
    return term


def _text(data, field, limit, errors, multiline=False) -> str:
    value = data.get(field) or ""
    if not isinstance(value, str):
        errors.setdefault(field, []).append("Must be text.")
        return ""
    value = value.strip() if multiline else re.sub(r"\s+", " ", value).strip()
    if len(value) > limit:
        errors.setdefault(field, []).append(f"At most {limit} characters.")
    if value and (problem := plain_text_problem(value)):
        errors.setdefault(field, []).append(problem)
    return value


def _clean(data: dict[str, Any], term: QuoteTerm | None, actor: User) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValidationError("Send a JSON object.")
    errors: dict[str, list[str]] = {}
    out: dict[str, Any] = {}
    kind = term.kind if term else data.get("kind")
    if term is None:
        if kind not in TERM_KINDS:
            errors["kind"] = ["Choose category, emotion or affirmation."]
        out["kind"] = kind
    if "name" in data or term is None:
        out["name"] = _text(data, "name", 120, errors)
        if not out["name"]:
            errors.setdefault("name", []).append("Required.")
    if "slug" in data or term is None:
        slug = _text(data, "slug", 120, errors) or slugify(out.get("name") or "")[:120]
        if not SLUG_RE.match(slug or "-"):
            errors.setdefault("slug", []).append("Use lowercase letters, numbers and hyphens.")
        elif slug in RESERVED:
            errors.setdefault("slug", []).append(f'"{slug}" is used by the site.')
        elif db.session.scalar(
            select(QuoteTerm.id).where(
                QuoteTerm.kind == kind,
                QuoteTerm.slug == slug,
                QuoteTerm.id != (term.id if term else 0),
            )
        ):
            errors.setdefault("slug", []).append("Another one of this kind uses this slug.")
        out["slug"] = slug
    for field, limit in (("description", 600), ("seo_title", 200), ("seo_description", 320)):
        if field in data:
            out[field] = _text(data, field, limit, errors) or (
                None if field.startswith("seo") else ""
            )
    if "introduction" in data:
        out["introduction"] = _text(data, "introduction", 6000, errors, multiline=True)
    if "canonical_url" in data:
        url = _text(data, "canonical_url", 500, errors)
        if url and not re.match(r"^https://[^\s<>\"']+$", url):
            errors.setdefault("canonical_url", []).append("Use a full https:// address.")
        out["canonical_url"] = url or None
    for field in ("is_featured", "noindex", "index_approved"):
        if field in data:
            if not isinstance(data[field], bool):
                errors.setdefault(field, []).append("Must be true or false.")
            out[field] = bool(data[field])
    if "position" in data:
        if not isinstance(data["position"], int) or not 0 <= data["position"] <= 10000:
            errors.setdefault("position", []).append("A number from 0 to 10000.")
        out["position"] = data["position"]
    if "image_id" in data:
        raw = data["image_id"]
        if raw not in (None, ""):
            asset = db.session.get(MediaAsset, raw) if isinstance(raw, int) else None
            if asset is None or asset.visibility != "public" or asset.status != "active":
                errors.setdefault("image_id", []).append("Choose an active public image.")
        out["image_id"] = raw or None
    if "topic_ids" in data:
        ids = data["topic_ids"]
        if not isinstance(ids, list) or len(ids) > 10:
            errors["topic_ids"] = ["At most 10 topics."]
        else:
            topics = list(db.session.scalars(select(Topic).where(Topic.id.in_(ids or [0]))))
            if len(topics) != len(set(ids)):
                errors["topic_ids"] = ["Unknown topic."]
            out["topics"] = topics
    if errors:
        raise ValidationError("Some details need attention.", details=errors)
    seo_fields = {"noindex", "index_approved", "canonical_url"}
    current = {f: getattr(term, f) for f in seo_fields} if term else {}
    if any(
        f in out and out[f] != current.get(f, False if f != "canonical_url" else None)
        for f in seo_fields
    ):
        require(actor, "seo", "Indexing and canonical settings need the SEO permission.")
    return out


def create(data: dict[str, Any], actor: User) -> QuoteTerm:
    require(actor, "taxonomy", "Managing quote categories needs topics.manage.")
    values = _clean(data, None, actor)
    topics = values.pop("topics", [])
    term = QuoteTerm(**values)
    term.topics = topics
    if term.index_approved:
        term.approved_by_id, term.approved_at = actor.id, datetime.now(UTC)
    db.session.add(term)
    db.session.flush()
    audit_service.record(
        "quote_term.created", "quote_term", term.id, actor=actor, details={"kind": term.kind}
    )
    return term


def update(term: QuoteTerm, data: dict[str, Any], actor: User) -> QuoteTerm:
    require(actor, "taxonomy", "Managing quote categories needs topics.manage.")
    values = _clean(data, term, actor)
    if "topics" in values:
        term.topics = values.pop("topics")
    if values.get("index_approved") and not term.index_approved:
        term.approved_by_id, term.approved_at = actor.id, datetime.now(UTC)
    for field, value in values.items():
        setattr(term, field, value)
    db.session.flush()
    audit_service.record(
        "quote_term.updated", "quote_term", term.id, actor=actor, details={"fields": sorted(values)}
    )
    record_public_change("quote_term", term.id, "quote_term_updated", actor)
    return term


def set_status(term: QuoteTerm, status: str, actor: User) -> QuoteTerm:
    require(actor, "taxonomy", "Managing quote categories needs topics.manage.")
    if status not in ("active", "archived"):
        raise ValidationError("Unknown status.")
    term.status = status
    audit_service.record(f"quote_term.{status}", "quote_term", term.id, actor=actor)
    record_public_change("quote_term", term.id, "quote_term_status", actor)
    return term


def reorder(kind: str, ids: list[int], actor: User) -> None:
    require(actor, "taxonomy", "Managing quote categories needs topics.manage.")
    if kind not in TERM_KINDS or not isinstance(ids, list):
        raise ValidationError("Send the kind and the ordered ids.")
    terms = {t.id: t for t in db.session.scalars(select(QuoteTerm).where(QuoteTerm.kind == kind))}
    for position, tid in enumerate(ids):
        if tid in terms:
            terms[tid].position = position
    audit_service.record(
        "quote_term.reordered", "quote_term", None, actor=actor, details={"kind": kind}
    )
    record_public_change("quote_term", None, "quote_terms_reordered", actor)


def delete(term: QuoteTerm, actor: User) -> None:
    require(actor, "taxonomy", "Managing quote categories needs topics.manage.")
    used = db.session.scalar(
        select(func.count())
        .select_from(quote_term_links)
        .where(quote_term_links.c.term_id == term.id)
    )
    if used:
        raise ValidationError(f"{used} quote(s) use this; archive it instead.")
    audit_service.record(
        "quote_term.deleted", "quote_term", term.id, actor=actor, details={"name": term.name}
    )
    db.session.delete(term)


# ---- public -----------------------------------------------------------------------------


def public_term(term: QuoteTerm, count: int) -> dict[str, Any]:
    return {
        "kind": term.kind,
        "slug": term.slug,
        "name": term.name,
        "description": term.description,
        "is_featured": term.is_featured,
        "path": path_of(term),
        "quote_count": count,
        "image": term.image.as_image()
        if term.image and term.image.visibility == "public"
        else None,
    }


def public_terms(kind: str) -> list[dict[str, Any]]:
    """Active terms of a kind that have published quotes (empty ones are not shown)."""
    counts = published_counts(kind)
    return [
        public_term(t, counts[t.id])
        for t in db.session.scalars(
            select(QuoteTerm)
            .where(QuoteTerm.kind == kind, QuoteTerm.status == "active")
            .order_by(QuoteTerm.position, QuoteTerm.name)
        )
        if counts.get(t.id)
    ]


def sitemap_entries() -> list[dict[str, Any]]:
    counts = published_counts()
    out = []
    for term in db.session.scalars(select(QuoteTerm).where(QuoteTerm.status == "active")):
        if is_indexable(term, counts.get(term.id, 0)):
            out.append(
                {
                    "type": "quote_term",
                    "path": path_of(term),
                    "priority": 0.5,
                    "changefreq": "weekly",
                    "lastmod": iso(term.updated_at),
                }
            )
    return out
