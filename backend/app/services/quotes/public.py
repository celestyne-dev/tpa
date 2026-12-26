"""Public quote library: cards, search, discovery pages and permalinks.

Only published quotes are ever returned. Individual quote pages are ``noindex`` unless an
editor approved one for indexing; category pages are indexable only when approved and
not empty. Engagement-based orderings ("popular", "most saved") use the anonymous daily
counters and aggregate save counts only — never individual behaviour — and fall back to
the latest quotes when there is no data (nothing is invented).
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, case, func, or_, select

from ...extensions import db
from ...models import Article, CollectionQuote, Quote, QuoteEventDaily, QuoteSave, QuoteTerm
from ...models.quotes import quote_term_links
from ...utils.errors import NotFoundError
from ..serializers import iso, public_article
from . import text as qtext
from .library import (
    AFFIRMATION_TYPES,
    TYPE_LABELS,
    attribution_line,
    live_condition,
    usage_permissions,
)
from .links import public_links
from .terms import is_indexable, path_of, public_term, public_terms, published_counts

MAX_PAGE_SIZE = 48
SORTS = ("relevance", "latest", "popular", "featured", "saved", "random")
POPULAR_DAYS = 90


def published():
    return live_condition()


def card(quote: Quote, *, detail: bool = False) -> dict[str, Any]:
    usage = usage_permissions(quote)
    image = None
    download = None
    if (
        quote.image is not None
        and quote.image.visibility == "public"
        and quote.image.status != "archived"
    ):
        image = quote.image.as_image()
        if image is not None:
            # The quote text is in the HTML next to the image: the alt text describes the
            # design only, so screen readers don't hear the quote twice.
            image["alt"] = quote.image_alt or ""
        if usage["downloads"]:
            download = quote.image.public_url
    data: dict[str, Any] = {
        "id": quote.public_id,
        "slug": quote.slug,
        "text": quote.text,
        "title": quote.title or None,
        "content_type": quote.content_type,
        "type_label": TYPE_LABELS[quote.content_type],
        "attribution": attribution_line(quote),
        "author": quote.author_name if quote.author_designation not in ("tpa", "unknown") else None,
        "is_tpa": quote.author_designation == "tpa",
        "source": (
            {
                "title": quote.source_title or None,
                "url": quote.source_url,
                "date": quote.source_date or None,
            }
            if (quote.source_title or quote.source_url)
            else None
        ),
        "path": f"/quotes/q/{quote.slug}",
        "image": image,
        "download_url": download,
        "can_share_image": usage["social"] and image is not None,
        "attribution_required": usage["attribution_required"],
        "categories": [
            {"slug": t.slug, "name": t.name, "kind": t.kind, "path": path_of(t)}
            for t in sorted(quote.terms, key=lambda t: (t.kind, t.position))
            if t.status == "active"
        ],
        "is_featured": quote.is_featured,
        "published_at": iso(quote.published_at),
    }
    if detail:
        data.update(
            reflection=quote.reflection or None,
            journal_prompt=quote.journal_prompt or None,
            attribution_detail=quote.attribution or None,
            audio=(
                {"url": quote.audio_url, "transcript": quote.audio_transcript}
                if quote.audio_url
                else None
            ),
            updated_at=iso(quote.content_modified_at or quote.published_at),
        )
    return data


def _pagination(page: int, page_size: int, total: int) -> dict[str, Any]:
    pages = max(1, math.ceil(total / page_size))
    return {
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": pages,
        "has_next": page < pages,
        "has_prev": page > 1,
    }


def _term_ids(kind: str, slug: str) -> int | None:
    return db.session.scalar(
        select(QuoteTerm.id).where(
            QuoteTerm.kind == kind, QuoteTerm.slug == slug, QuoteTerm.status == "active"
        )
    )


def _popularity():
    since = datetime.now(UTC).date() - timedelta(days=POPULAR_DAYS)
    return (
        select(QuoteEventDaily.quote_id, func.sum(QuoteEventDaily.count).label("score"))
        .where(QuoteEventDaily.day >= since, QuoteEventDaily.quote_id > 0)
        .group_by(QuoteEventDaily.quote_id)
        .subquery()
    )


def _saves():
    return (
        select(QuoteSave.quote_id, func.count().label("saves"))
        .group_by(QuoteSave.quote_id)
        .subquery()
    )


def search(args: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Published quotes by text, author, title, category, theme or tag, with filters."""
    q = (args.get("q") or "").strip()[:120]
    conditions = [published()]
    words = qtext.normalise(q).split()[:8]
    term_match_ids: list[int] = []
    if words:
        like_all = [Quote.normalized_text.like(f"%{w}%") for w in words]
        # A word may also match a category/theme name or a tag.
        name_like = f"%{q}%"
        term_match_ids = list(
            db.session.scalars(
                select(QuoteTerm.id).where(
                    QuoteTerm.status == "active", QuoteTerm.name.ilike(name_like)
                )
            )
        )
        from ...models import Tag
        from ...models.quotes import quote_tags

        tag_quotes = (
            select(quote_tags.c.quote_id)
            .join(Tag, Tag.id == quote_tags.c.tag_id)
            .where(Tag.name.ilike(name_like))
        )
        options = [and_(*like_all), Quote.id.in_(tag_quotes)]
        if term_match_ids:
            options.append(
                Quote.id.in_(
                    select(quote_term_links.c.quote_id).where(
                        quote_term_links.c.term_id.in_(term_match_ids)
                    )
                )
            )
        conditions.append(or_(*options))
    for kind, key in (
        ("category", "category"),
        ("emotion", "emotion"),
        ("affirmation", "affirmation_category"),
    ):
        slug = args.get(key)
        if slug:
            tid = _term_ids(kind, str(slug)[:120])
            conditions.append(
                Quote.id.in_(
                    select(quote_term_links.c.quote_id).where(
                        quote_term_links.c.term_id == (tid or 0)
                    )
                )
            )
    kind = args.get("type")
    if kind == "affirmations":
        conditions.append(Quote.content_type.in_(AFFIRMATION_TYPES))
    elif kind == "quotes":
        conditions.append(~Quote.content_type.in_(AFFIRMATION_TYPES))
    elif kind in TYPE_LABELS:
        conditions.append(Quote.content_type == kind)
    if args.get("featured") in (True, "true", "1"):
        conditions.append(Quote.is_featured.is_(True))
    if author := (args.get("author") or "").strip()[:160]:
        conditions.append(Quote.author_name == author)
    try:
        page = max(1, int(args.get("page") or 1))
        page_size = min(MAX_PAGE_SIZE, max(1, int(args.get("page_size") or 24)))
    except (TypeError, ValueError):
        page, page_size = 1, 24
    sort = args.get("sort") if args.get("sort") in SORTS else ("relevance" if words else "latest")
    total = db.session.scalar(select(func.count(Quote.id)).where(*conditions)) or 0
    stmt = select(Quote).where(*conditions)
    if sort == "relevance" and words:
        phrase = " ".join(words)
        stmt = stmt.order_by(
            case(
                (Quote.normalized_text.like(f"{phrase}%"), 0),
                (Quote.normalized_text.like(f"%{phrase}%"), 1),
                else_=2,
            ),
            Quote.is_featured.desc(),
            Quote.published_at.desc(),
            Quote.id.desc(),
        )
    elif sort == "popular":
        pop = _popularity()
        stmt = stmt.outerjoin(pop, pop.c.quote_id == Quote.id).order_by(
            func.coalesce(pop.c.score, 0).desc(), Quote.published_at.desc(), Quote.id.desc()
        )
    elif sort == "saved":
        saves = _saves()
        stmt = stmt.outerjoin(saves, saves.c.quote_id == Quote.id).order_by(
            func.coalesce(saves.c.saves, 0).desc(), Quote.published_at.desc(), Quote.id.desc()
        )
    elif sort == "featured":
        stmt = stmt.order_by(Quote.is_featured.desc(), Quote.published_at.desc(), Quote.id.desc())
    elif sort == "random":
        stmt = stmt.order_by(func.random())
    else:
        stmt = stmt.order_by(Quote.published_at.desc(), Quote.id.desc())
    rows = db.session.scalars(stmt.offset((page - 1) * page_size).limit(page_size))
    items = [card(q) for q in rows]
    meta = {"pagination": _pagination(page, page_size, total), "sort": sort}
    if words and page == 1:
        meta["collections"] = matching_collections(q)
        meta["terms"] = [
            public_term(t, published_counts().get(t.id, 0))
            for t in db.session.scalars(
                select(QuoteTerm).where(QuoteTerm.id.in_(term_match_ids or [0]))
            )
        ][:6]
    return items, meta


def matching_collections(q: str, limit: int = 6) -> list[dict[str, Any]]:
    """Published collections whose title, excerpt or quotes match."""
    from ..article_service import quotes_published_filter

    like = f"%{q.strip()[:120]}%"
    words = qtext.normalise(q).split()[:8]
    by_quote = (
        select(CollectionQuote.collection_id)
        .join(Quote, Quote.id == CollectionQuote.quote_id)
        .where(published(), *[Quote.normalized_text.like(f"%{w}%") for w in words])
    )
    rows = db.session.scalars(
        select(Article)
        .where(
            quotes_published_filter(),
            or_(Article.title.ilike(like), Article.excerpt.ilike(like), Article.id.in_(by_quote)),
        )
        .order_by(Article.published_at.desc())
        .limit(limit)
    )
    return [public_article(a, include_body=False) for a in rows]


def suggestions(q: str) -> list[dict[str, Any]]:
    """Type-ahead suggestions: categories, themes, authors and collections (nothing is
    stored about what people type)."""
    q = (q or "").strip()[:60]
    if len(q) < 2:
        return []
    like = f"%{q}%"
    out = []
    counts = published_counts()
    for t in db.session.scalars(
        select(QuoteTerm)
        .where(QuoteTerm.status == "active", QuoteTerm.name.ilike(like))
        .order_by(QuoteTerm.kind, QuoteTerm.position)
        .limit(6)
    ):
        if counts.get(t.id):
            out.append({"type": t.kind, "label": t.name, "path": path_of(t)})
    for (name,) in db.session.execute(
        select(Quote.author_name)
        .where(
            published(),
            Quote.author_name.ilike(like),
            Quote.author_designation.in_(("original", "attributed")),
        )
        .group_by(Quote.author_name)
        .order_by(func.count().desc())
        .limit(4)
    ):
        out.append({"type": "author", "label": name, "query": {"author": name}})
    from ..article_service import quotes_published_filter

    for a in db.session.scalars(
        select(Article).where(quotes_published_filter(), Article.title.ilike(like)).limit(4)
    ):
        out.append({"type": "collection", "label": a.title, "path": f"/quotes/{a.slug}"})
    return out[:12]


# ---- pages ---------------------------------------------------------------------------------


def _by_ids(ids: list[int]) -> list[Quote]:
    if not ids:
        return []
    found = {
        q.id: q for q in db.session.scalars(select(Quote).where(Quote.id.in_(ids), published()))
    }
    return [found[i] for i in ids if i in found]


def latest(
    limit: int, *, kind: str | None = None, term_id: int | None = None, featured=None, exclude=()
) -> list[Quote]:
    stmt = select(Quote).where(published())
    if kind == "affirmations":
        stmt = stmt.where(Quote.content_type.in_(AFFIRMATION_TYPES))
    elif kind == "quotes":
        stmt = stmt.where(~Quote.content_type.in_(AFFIRMATION_TYPES))
    if term_id:
        stmt = stmt.where(
            Quote.id.in_(
                select(quote_term_links.c.quote_id).where(quote_term_links.c.term_id == term_id)
            )
        )
    if featured:
        stmt = stmt.where(Quote.is_featured.is_(True))
    if exclude:
        stmt = stmt.where(~Quote.id.in_(list(exclude)))
    return list(
        db.session.scalars(stmt.order_by(Quote.published_at.desc(), Quote.id.desc()).limit(limit))
    )


def popular(limit: int, kind: str | None = None, exclude=()) -> list[Quote]:
    pop = _popularity()
    stmt = (
        select(Quote)
        .join(pop, pop.c.quote_id == Quote.id)
        .where(published(), pop.c.score > 0)
        .order_by(pop.c.score.desc(), Quote.id.desc())
    )
    if kind == "affirmations":
        stmt = stmt.where(Quote.content_type.in_(AFFIRMATION_TYPES))
    elif kind == "quotes":
        stmt = stmt.where(~Quote.content_type.in_(AFFIRMATION_TYPES))
    if exclude:
        stmt = stmt.where(~Quote.id.in_(list(exclude)))
    return list(db.session.scalars(stmt.limit(limit)))


def with_images(limit: int, exclude=()) -> list[Quote]:
    stmt = select(Quote).where(published(), Quote.image_id.is_not(None))
    if exclude:
        stmt = stmt.where(~Quote.id.in_(list(exclude)))
    return list(db.session.scalars(stmt.order_by(Quote.published_at.desc()).limit(limit)))


def collections_for_terms(term_ids: list[int], limit: int = 6) -> list[dict[str, Any]]:
    from ..article_service import quotes_published_filter

    if not term_ids:
        return []
    coll_ids = (
        select(CollectionQuote.collection_id)
        .join(quote_term_links, quote_term_links.c.quote_id == CollectionQuote.quote_id)
        .where(quote_term_links.c.term_id.in_(term_ids))
    )
    rows = db.session.scalars(
        select(Article)
        .where(quotes_published_filter(), Article.id.in_(coll_ids))
        .order_by(Article.published_at.desc())
        .limit(limit)
    )
    return [public_article(a, include_body=False) for a in rows]


def term_page(kind: str, slug: str, page: int = 1, page_size: int = 24) -> dict[str, Any]:
    term = db.session.scalar(
        select(QuoteTerm).where(
            QuoteTerm.kind == kind, QuoteTerm.slug == slug, QuoteTerm.status == "active"
        )
    )
    if term is None:
        raise NotFoundError("Category not found.")
    count = published_counts().get(term.id, 0)
    args = {"page": page, "page_size": page_size, "sort": "featured"}
    args["affirmation_category" if kind == "affirmation" else kind] = slug
    items, meta = search(args)
    return {
        "term": {
            **public_term(term, count),
            "introduction": term.introduction or None,
            "seo": {
                "title": term.seo_title or None,
                "description": term.seo_description or term.description or None,
                "canonical_url": term.canonical_url,
                "no_index": not is_indexable(term, count),
            },
            "topics": [
                {"slug": t.slug, "name": t.name} for t in term.topics if t.status == "active"
            ],
        },
        "quotes": items,
        "pagination": meta["pagination"],
        "collections": collections_for_terms([term.id]),
        "resources": public_links("term", term.id, limit=4),
        "related_terms": [public_term(t, c) for t, c in _related_terms(term)],
    }


def _related_terms(term: QuoteTerm, limit: int = 6) -> list[tuple[QuoteTerm, int]]:
    """Other terms that share quotes with this one, most overlap first."""
    other = quote_term_links.alias("other")
    rows = db.session.execute(
        select(other.c.term_id, func.count())
        .join(quote_term_links, quote_term_links.c.quote_id == other.c.quote_id)
        .join(Quote, Quote.id == other.c.quote_id)
        .where(quote_term_links.c.term_id == term.id, other.c.term_id != term.id, published())
        .group_by(other.c.term_id)
        .order_by(func.count().desc())
        .limit(limit * 2)
    ).all()
    counts = published_counts()
    out = []
    for tid, _n in rows:
        t = db.session.get(QuoteTerm, tid)
        if t is not None and t.status == "active" and counts.get(t.id):
            out.append((t, counts[t.id]))
    return out[:limit]


def quote_page(slug: str) -> dict[str, Any]:
    quote = db.session.scalar(select(Quote).where(Quote.slug == slug, published()))
    if quote is None:
        raise NotFoundError("Quote not found.")
    from ..article_service import quotes_published_filter

    collections = [
        public_article(a, include_body=False)
        for a in db.session.scalars(
            select(Article)
            .join(CollectionQuote, CollectionQuote.collection_id == Article.id)
            .where(CollectionQuote.quote_id == quote.id, quotes_published_filter())
            .order_by(Article.published_at.desc())
            .limit(4)
        )
    ]
    term_ids = [t.id for t in quote.terms if t.status == "active"]
    related: list[Quote] = []
    if term_ids:
        related = list(
            db.session.scalars(
                select(Quote)
                .where(
                    published(),
                    Quote.id != quote.id,
                    Quote.id.in_(
                        select(quote_term_links.c.quote_id).where(
                            quote_term_links.c.term_id.in_(term_ids)
                        )
                    ),
                )
                .order_by(Quote.is_featured.desc(), Quote.published_at.desc())
                .limit(6)
            )
        )
    if len(related) < 3:
        related += latest(6 - len(related), exclude={quote.id, *(r.id for r in related)})
    resources = public_links("quote", quote.id, limit=3)
    if not resources and term_ids:
        resources = public_links("term", term_ids[0], limit=3)
    indexable = bool(quote.indexable and quote.approval_status == "approved")
    return {
        "quote": card(quote, detail=True),
        "collections": collections,
        "related": [card(r) for r in related],
        "resources": resources,
        "seo": {"no_index": not indexable},
    }


def all_slugs(limit: int = 50000) -> list[str]:
    """Published quote slugs (for prerendering share pages)."""
    return list(
        db.session.scalars(
            select(Quote.slug).where(published()).order_by(Quote.published_at.desc()).limit(limit)
        )
    )


def indexable_quote_entries() -> list[dict[str, Any]]:
    return [
        {
            "type": "quote",
            "path": f"/quotes/q/{slug}",
            "priority": 0.3,
            "changefreq": "monthly",
            "lastmod": iso(at),
        }
        for slug, at in db.session.execute(
            select(Quote.slug, Quote.content_modified_at).where(
                published(), Quote.indexable.is_(True), Quote.approval_status == "approved"
            )
        )
    ]


__all__ = [
    "card",
    "search",
    "suggestions",
    "term_page",
    "quote_page",
    "latest",
    "popular",
    "with_images",
    "public_terms",
]
