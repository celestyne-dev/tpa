"""The /quotes and /affirmations landing pages: configurable sections.

Quotes Studio › Homepage settings stores, per page, an ordered list of sections with
``enabled``, ``title``, ``mode`` (automatic or manual picks), ``count`` and ``layout``
(grid or carousel). The public endpoint returns only sections that have something to
show, so an empty library never produces empty headings. A CMS page published at
``/quotes`` still replaces the built-in page entirely (unchanged behaviour).
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from sqlalchemy import select

from ...extensions import db
from ...models import Article, Quote, SiteSetting, User
from ...utils.errors import ValidationError
from ...utils.validation import plain_text_problem
from .. import audit_service
from ..publication_service import record_public_change
from ..serializers import public_article
from . import daily, public
from .library import require
from .links import public_card
from .terms import public_terms

PAGES = ("quotes", "affirmations")
LAYOUTS = ("grid", "carousel")
MODES = ("auto", "manual")
QUOTE_SECTIONS = {
    "hero": "Editorial introduction",
    "search": "Quote search",
    "daily": "Quote of the Day",
    "topics": "Browse by topic",
    "emotions": "Browse by emotion",
    "featured": "Featured quotes",
    "latest": "Latest quotes",
    "popular": "Popular quotes",
    "affirmations": "Daily affirmations",
    "pictures": "Inspirational picture quotes",
    "collections": "Featured quote collections",
    "resources": "Recommended reading and resources",
    "newsletter": "The Positive Reset newsletter",
}
AFFIRMATION_SECTIONS = {
    "hero": "Editorial introduction",
    "daily": "Affirmation of the Day",
    "categories": "Browse affirmations",
    "morning": "Morning affirmations",
    "evening": "Bedtime affirmations",
    "featured": "Featured affirmations",
    "latest": "Latest affirmations",
    "random": "A random affirmation",
    "saved": "Your saved affirmations",
    "collections": "Affirmation collections",
    "resources": "Related resources",
    "newsletter": "The Positive Reset newsletter",
}
DEFAULT_COUNTS = {
    "featured": 6,
    "latest": 9,
    "popular": 6,
    "affirmations": 6,
    "pictures": 6,
    "collections": 3,
    "resources": 3,
    "morning": 6,
    "evening": 6,
    "categories": 15,
    "topics": 35,
    "emotions": 20,
}
CAROUSEL = {"pictures", "affirmations", "popular"}
HERO_DEFAULT = {
    "quotes": {
        "eyebrow": "Words to live by",
        "title": "Quotes for a better mindset",
        "text": "Original reflections from Think Positive Always and carefully "
        "attributed quotes on confidence, resilience, healing and everyday hope — to "
        "read, save and share.",
    },
    "affirmations": {
        "eyebrow": "Gentle words for every day",
        "title": "Affirmations",
        "text": "Short, kind sentences to steady your thoughts in the morning, at "
        "work and before sleep. They are for reflection and encouragement, not a "
        "replacement for professional support.",
    },
}


def _catalogue(page: str) -> dict[str, str]:
    return QUOTE_SECTIONS if page == "quotes" else AFFIRMATION_SECTIONS


def defaults(page: str) -> dict[str, Any]:
    sections = [
        {
            "key": key,
            "enabled": True,
            "title": label,
            "mode": "auto",
            "ids": [],
            "count": DEFAULT_COUNTS.get(key, 6),
            "layout": "carousel" if key in CAROUSEL else "grid",
        }
        for key, label in _catalogue(page).items()
    ]
    return {"hero": deepcopy(HERO_DEFAULT[page]), "sections": sections}


def config(page: str) -> dict[str, Any]:
    if page not in PAGES:
        raise ValidationError("Unknown page.")
    row = db.session.get(SiteSetting, f"quotes.home.{page}")
    base = defaults(page)
    if row is None or not isinstance(row.value, dict):
        return base
    stored = row.value
    by_key = {
        s["key"]: s
        for s in stored.get("sections", [])
        if isinstance(s, dict) and s.get("key") in _catalogue(page)
    }
    ordered = [
        {**next(d for d in base["sections"] if d["key"] == k), **v} for k, v in by_key.items()
    ]
    ordered += [d for d in base["sections"] if d["key"] not in by_key]  # new section types
    return {"hero": {**base["hero"], **(stored.get("hero") or {})}, "sections": ordered}


def update_config(page: str, data: dict[str, Any], actor: User) -> dict[str, Any]:
    require(actor, "publish", "Changing the quotes pages needs articles.publish.")
    if page not in PAGES or not isinstance(data, dict):
        raise ValidationError("Unknown page.")
    catalogue = _catalogue(page)
    errors: list[str] = []
    hero = data.get("hero") or {}
    clean_hero = {}
    for field, limit in (("eyebrow", 60), ("title", 120), ("text", 600)):
        value = str(hero.get(field) or "").strip()
        if len(value) > limit or (value and plain_text_problem(value)):
            errors.append(f"Introduction {field}: plain text, at most {limit} characters.")
        clean_hero[field] = value
    sections = []
    seen = set()
    for raw in data.get("sections") or []:
        if not isinstance(raw, dict) or raw.get("key") not in catalogue or raw["key"] in seen:
            errors.append("Unknown or repeated section.")
            continue
        seen.add(raw["key"])
        title = str(raw.get("title") or catalogue[raw["key"]]).strip()[:80]
        if plain_text_problem(title):
            errors.append(f"{raw['key']}: plain text titles only.")
        count = raw.get("count", DEFAULT_COUNTS.get(raw["key"], 6))
        if not isinstance(count, int) or not 1 <= count <= 48:
            errors.append(f"{raw['key']}: show between 1 and 48 items.")
        ids = raw.get("ids") or []
        if not isinstance(ids, list) or len(ids) > 48 or not all(isinstance(i, int) for i in ids):
            errors.append(f"{raw['key']}: choose up to 48 items.")
            ids = []
        sections.append(
            {
                "key": raw["key"],
                "enabled": bool(raw.get("enabled", True)),
                "title": title,
                "mode": raw.get("mode") if raw.get("mode") in MODES else "auto",
                "ids": ids,
                "count": count if isinstance(count, int) else 6,
                "layout": raw.get("layout") if raw.get("layout") in LAYOUTS else "grid",
            }
        )
    if errors:
        raise ValidationError("Some sections need attention.", details={"sections": errors})
    row = db.session.get(SiteSetting, f"quotes.home.{page}")
    if row is None:
        row = SiteSetting(key=f"quotes.home.{page}")
        db.session.add(row)
    row.value = {"hero": clean_hero, "sections": sections}
    row.updated_by_id = actor.id
    audit_service.record("quotes.home_updated", "site_setting", f"quotes.home.{page}", actor=actor)
    record_public_change("quotes_home", page, "quotes_home_updated", actor)
    return config(page)


# ---- public payload -----------------------------------------------------------------------


def _quotes(section, auto, shown: set[int]) -> list[dict[str, Any]]:
    if section["mode"] == "manual" and section["ids"]:
        picks = [q for q in public._by_ids(section["ids"]) if q.id not in shown]
    else:
        picks = auto(section["count"], shown)
    picks = picks[: section["count"]]
    shown.update(q.id for q in picks)
    return [public.card(q) for q in picks]


def _collections(section, kind: str) -> list[dict[str, Any]]:
    from ..article_service import quotes_published_filter

    if section["mode"] == "manual" and section["ids"]:
        rows = {
            a.id: a
            for a in db.session.scalars(
                select(Article).where(Article.id.in_(section["ids"]), quotes_published_filter())
            )
        }
        found = [rows[i] for i in section["ids"] if i in rows]
    else:
        stmt = select(Article).where(quotes_published_filter())
        if kind == "affirmations":
            stmt = stmt.where(Article.title.ilike("%affirmation%"))
        else:
            stmt = stmt.order_by(Article.featured.desc())
        found = list(
            db.session.scalars(stmt.order_by(Article.published_at.desc()).limit(section["count"]))
        )
    return [public_article(a, include_body=False) for a in found[: section["count"]]]


def _resources(section) -> list[dict[str, Any]]:
    from ..article_service import list_articles

    if section["mode"] == "manual" and section["ids"]:
        # Manual resources are stored as article ids (links to other types use quote links).
        return [c for c in (public_card("article", i) for i in section["ids"]) if c]
    items, _ = list_articles(page=1, page_size=section["count"])
    return [
        {
            "type": "article",
            "type_label": "Article",
            "title": a["title"],
            "excerpt": a["excerpt"],
            "path": f"/articles/{a['slug']}",
            "image": a["image"],
        }
        for a in items
    ]


def payload(page: str) -> dict[str, Any]:
    cfg = config(page)
    shown: set[int] = set()
    today = daily.public_today()
    out = []
    kind = "affirmations" if page == "affirmations" else "quotes"
    for section in cfg["sections"]:
        if not section["enabled"]:
            continue
        key = section["key"]
        entry: dict[str, Any] = {"key": key, "title": section["title"], "layout": section["layout"]}
        if key in ("hero", "search", "newsletter", "saved"):
            out.append(entry)
            continue
        if key == "daily":
            item = today["affirmation" if page == "affirmations" else "quote"]
            if item:
                entry["item"] = item
                entry["date"] = today["date"]
                out.append(entry)
            continue
        if key in ("topics", "emotions", "categories"):
            term_kind = {"topics": "category", "emotions": "emotion", "categories": "affirmation"}[
                key
            ]
            terms = public_terms(term_kind)
            if section["mode"] == "manual" and section["ids"]:
                from ...models import QuoteTerm

                rows = {
                    t.id: t.slug
                    for t in db.session.scalars(
                        select(QuoteTerm).where(QuoteTerm.id.in_(section["ids"]))
                    )
                }
                order = {rows[i]: n for n, i in enumerate(section["ids"]) if i in rows}
                terms = sorted(
                    (t for t in terms if t["slug"] in order), key=lambda t: order[t["slug"]]
                )
            entry["terms"] = terms[: section["count"]]
        elif key == "featured":
            entry["items"] = _quotes(
                section, lambda n, s: public.latest(n, kind=kind, featured=True, exclude=s), shown
            )
        elif key == "latest":
            entry["items"] = _quotes(
                section, lambda n, s: public.latest(n, kind=kind, exclude=s), shown
            )
        elif key == "popular":
            entry["items"] = _quotes(
                section, lambda n, s: public.popular(n, kind=kind, exclude=s), shown
            )
        elif key == "affirmations":
            entry["items"] = _quotes(
                section, lambda n, s: public.latest(n, kind="affirmations", exclude=s), shown
            )
        elif key == "pictures":
            entry["items"] = _quotes(section, lambda n, s: public.with_images(n, exclude=s), shown)
        elif key in ("morning", "evening"):
            slug = "morning-mindset" if key == "morning" else "evening-reflection"
            from ...models import QuoteTerm

            tid = db.session.scalar(
                select(QuoteTerm.id).where(
                    QuoteTerm.kind == "affirmation",
                    QuoteTerm.slug == slug,
                    QuoteTerm.status == "active",
                )
            )
            entry["items"] = _quotes(
                section,
                lambda n, s, tid=tid: (
                    public.latest(n, kind="affirmations", term_id=tid, exclude=s) if tid else []
                ),
                shown,
            )
            entry["path"] = f"/affirmations/{slug}"
        elif key == "random":
            pool = list(
                db.session.scalars(
                    select(Quote)
                    .where(public.published(), Quote.content_type == "affirmation")
                    .limit(500)
                )
            )
            if pool:
                import random

                entry["items"] = [public.card(random.choice(pool))]  # noqa: S311 - not security
        elif key == "collections":
            entry["collections"] = _collections(section, kind)
        elif key == "resources":
            entry["resources"] = _resources(section)
        if any(entry.get(k) for k in ("items", "terms", "collections", "resources")):
            out.append(entry)
    has_quotes = db.session.scalar(select(Quote.id).where(public.published()).limit(1)) is not None
    return {
        "page": page,
        "hero": cfg["hero"],
        "sections": out,
        "has_quotes": has_quotes,
        "daily": today,
    }
