"""Technical SEO: per-article checks, the audit dashboard and sitemap entries.

Checks are practical and non-blocking. Length hints are guidance (search
engines truncate by pixel width, not a fixed character count); nothing here
promises rankings.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

from flask import current_app
from sqlalchemy import func, select

from ..cms.blocks import (
    blocks_word_count,
    heading_outline,
    internal_links,
    media_ids,
    strip_inline_links,
)
from ..cms.legal_review import PENDING, pending_legal_review
from ..cms.templates import LEGAL_DOCUMENTS, POLICY_PATHS
from ..extensions import db
from ..models import Article, MediaAsset, Page, Redirect, SiteSetting, Topic
from . import publication_service
from .serializers import iso

# Mirrors frontend/src/config/navigation.js (a test keeps them in sync).
STATIC_PATHS: list[tuple[str, float, str]] = [
    ("/", 1.0, "weekly"),
    ("/articles", 0.9, "daily"),
    ("/authors", 0.5, "weekly"),
    ("/topics", 0.7, "weekly"),
    ("/shop", 0.8, "weekly"),
    ("/free-resources", 0.8, "monthly"),
    ("/resources", 0.8, "weekly"),
    ("/courses", 0.8, "weekly"),
    ("/membership", 0.7, "weekly"),
    ("/newsletter", 0.7, "monthly"),
    ("/partner-with-us", 0.6, "monthly"),
    ("/advertise", 0.5, "monthly"),
    ("/about", 0.6, "monthly"),
    ("/contact", 0.5, "yearly"),
    ("/privacy-policy", 0.2, "yearly"),
    ("/terms", 0.2, "yearly"),
    ("/affiliate-disclosure", 0.2, "yearly"),
]


# Built-in legal pages whose shared wording is still pending legal review: noindex and
# left out of the sitemap until reviewed (the frontend reads the same file).
BUILT_IN_PENDING_LEGAL = frozenset(
    doc["path"]
    for key, doc in LEGAL_DOCUMENTS.items()
    if key != "privacy_revised" and doc.get("review_status") == PENDING
)


def _site() -> str:
    return current_app.config.get("SITE_URL", "").rstrip("/")


def article_path(slug: str, content_type: str = "article") -> str:
    return f"/quotes/{slug}" if content_type == "quotes" else f"/articles/{slug}"


def article_url(slug: str, content_type: str = "article") -> str:
    return f"{_site()}{article_path(slug, content_type)}"


def _check(code: str, severity: str, message: str, field: str | None = None) -> dict[str, Any]:
    return {"code": code, "severity": severity, "message": message, "field": field}


# ---- internal link verification ---------------------------------------------------------


def _known_paths() -> tuple[set[str], set[str], set[str], set[str]]:
    articles = set(
        db.session.scalars(
            select(Article.slug).where(
                Article.status == "published", Article.content_type == "article"
            )
        )
    )
    quotes = {
        f"/quotes/{slug}"
        for slug in db.session.scalars(
            select(Article.slug).where(
                Article.status == "published", Article.content_type == "quotes"
            )
        )
    }
    # The Quotes landing page counts as a page once there is a collection to show
    # (menus leave the link out until then).
    quotes |= {"/quotes"} if quotes else set()
    topics = set(db.session.scalars(select(Topic.slug).where(Topic.status == "active")))
    redirects = set(
        db.session.scalars(select(Redirect.source_path).where(Redirect.is_active.is_(True)))
    )
    pages = set(
        db.session.scalars(
            select(Page.published_path).where(
                Page.status == "published", Page.published_path.is_not(None)
            )
        )
    )
    from ..models import Product, ProductCollection

    shop = {
        f"/shop/{slug}"
        for slug in db.session.scalars(
            select(Product.published_slug).where(
                Product.status == "published", Product.published_slug.is_not(None)
            )
        )
    } | {
        f"/shop/collections/{slug}"
        for slug in db.session.scalars(
            select(ProductCollection.slug).where(ProductCollection.is_active.is_(True))
        )
    }
    # App pages that exist without CMS records (sign-in, account and staff entry points).
    commerce_pages = {
        "/cart",
        "/account",
        "/account/library",
        "/account/orders",
        "/account/settings",
        "/purchases",
        "/login",
        "/register",
        "/forgot-password",
        "/admin/login",
        "/account/learning",
    }
    from ..models import Course

    courses = {
        f"/courses/{slug}"
        for slug in db.session.scalars(select(Course.slug).where(Course.status == "published"))
    }
    return (
        # The policy pages answer 200 (as a noindex draft until published), so links to
        # them are not broken.
        {p for p, _, _ in STATIC_PATHS}
        | POLICY_PATHS
        | pages
        | shop
        | commerce_pages
        | courses
        | quotes,
        articles,
        topics,
        redirects,
    )


def broken_links(hrefs: list[str], known=None) -> list[str]:
    static, articles, topics, redirects = known or _known_paths()
    broken = []
    for href in hrefs:
        path = href.split("#", 1)[0].split("?", 1)[0]
        path = path.rstrip("/") if len(path) > 1 else path
        if path in static or path in redirects:
            continue
        if path.startswith("/articles/") and path.removeprefix("/articles/") in articles:
            continue
        if path.startswith("/topics/") and path.removeprefix("/topics/") in topics:
            continue
        broken.append(href)
    return broken


# ---- per-article checks -----------------------------------------------------------------


def check_values(article: Article, values: dict[str, Any], known=None) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    title = (values.get("title") or "").strip()
    seo_title = (values.get("seo_title") or "").strip()
    description = (values.get("meta_description") or "").strip()
    excerpt = (values.get("excerpt") or "").strip()
    body = values.get("body") or []
    words = blocks_word_count(body)

    if not title:
        checks.append(_check("missing_title", "error", "The article has no title.", "title"))
    effective_title = seo_title or title
    if not seo_title:
        checks.append(
            _check(
                "missing_seo_title",
                "info",
                "No SEO title set; the article title is used in search results.",
                "seo_title",
            )
        )
    if len(effective_title) > 65:
        checks.append(
            _check(
                "long_title",
                "info",
                f"The search title is {len(effective_title)} characters and may be shortened "
                "in results. Put the important words first.",
                "seo_title",
            )
        )
    if not description:
        checks.append(
            _check(
                "missing_meta_description",
                "warning",
                "No meta description. Search engines may pick a random snippet"
                + (" (the excerpt is used as a fallback)." if excerpt else "."),
                "meta_description",
            )
        )
    elif len(description) > 160:
        checks.append(
            _check(
                "long_meta_description",
                "info",
                f"The meta description is {len(description)} characters; long descriptions "
                "are often truncated.",
                "meta_description",
            )
        )
    elif len(description) < 50:
        checks.append(
            _check(
                "short_meta_description",
                "info",
                "The meta description is very short; describe what readers will learn.",
                "meta_description",
            )
        )
    if not body or words == 0:
        checks.append(_check("empty_content", "error", "The article has no content.", "body"))
    elif words < 250:
        checks.append(
            _check(
                "thin_content",
                "info",
                f"The article has {words} words. Short articles can be fine, but make sure "
                "it fully answers the reader's question.",
                "body",
            )
        )

    # Headings: one H1 (the title), then H2 sections with optional H3 inside them.
    outline = heading_outline(body)
    seen_h2 = False
    for level, text in outline:
        if level == 2:
            seen_h2 = True
        elif level == 3 and not seen_h2:
            checks.append(
                _check(
                    "heading_hierarchy",
                    "warning",
                    f'The subheading "{text[:60]}" (H3) appears before any H2 section heading.',
                    "body",
                )
            )
            break
    if words > 600 and not outline:
        checks.append(
            _check(
                "no_headings",
                "info",
                "Long articles are easier to scan with section headings.",
                "body",
            )
        )

    featured_id = values.get("featured_image_id")
    asset_ids = media_ids(body) | {featured_id, values.get("social_image_id")} - {None}
    assets = (
        {
            a.id: a
            for a in db.session.scalars(select(MediaAsset).where(MediaAsset.id.in_(asset_ids)))
        }
        if asset_ids
        else {}
    )
    featured = assets.get(featured_id)
    if not featured:
        checks.append(
            _check(
                "missing_featured_image",
                "warning",
                "No featured image. It is also used for social sharing previews.",
                "featured_image_id",
            )
        )
    else:
        if not featured.alt_text.strip():
            checks.append(
                _check(
                    "featured_alt_missing",
                    "warning",
                    "The featured image has no alt text. Add it in the media library.",
                    "featured_image_id",
                )
            )
        if not featured.width or not featured.height:
            checks.append(
                _check(
                    "image_dimensions_missing",
                    "warning",
                    "The featured image has no recorded dimensions (layout shift risk).",
                    "featured_image_id",
                )
            )
    for index, block in enumerate(body):
        refs = []
        if block.get("type") == "image":
            refs = [(block.get("media_id"), block.get("alt"))]
        elif block.get("type") == "gallery":
            refs = [(i.get("media_id"), i.get("alt")) for i in block.get("items", [])]
        for media_id, alt in refs:
            asset = assets.get(media_id)
            if asset is None:
                checks.append(
                    _check(
                        "image_missing", "error", f"Block {index + 1} uses a missing image.", "body"
                    )
                )
            elif not (alt or asset.alt_text).strip():
                checks.append(
                    _check(
                        "image_alt_missing",
                        "warning",
                        f"An image in block {index + 1} has no alt text.",
                        "body",
                    )
                )

    for href in broken_links(internal_links(body), known):
        checks.append(
            _check(
                "broken_internal_link",
                "warning",
                f"The link {href} does not point to a published page.",
                "body",
            )
        )

    canonical = (values.get("canonical_url") or "").strip()
    own_url = article_url(values.get("slug") or article.slug, article.content_type)
    if canonical and canonical.rstrip("/") != own_url:
        checks.append(
            _check(
                "external_canonical",
                "info",
                "The canonical URL points elsewhere, so search engines are asked to index that "
                "URL instead. The article is left out of the sitemap.",
                "canonical_url",
            )
        )
        dupes = db.session.scalar(
            select(func.count(Article.id)).where(
                Article.canonical_url == canonical, Article.id != article.id
            )
        )
        if dupes:
            checks.append(
                _check(
                    "duplicate_canonical",
                    "warning",
                    f"{dupes} other article(s) use the same canonical URL.",
                    "canonical_url",
                )
            )
    if values.get("noindex") and article.content_type == "quotes":
        checks.append(
            _check(
                "noindex",
                "info",
                "Indexing is off (the default for new quote collections): it won't appear in "
                "search results or the sitemap. Turn indexing on in SEO once the quality "
                "checks below are done.",
                "noindex",
            )
        )
    elif values.get("noindex"):
        checks.append(
            _check(
                "noindex",
                "warning",
                "Indexing is disabled: the article will not appear in search results or the "
                "sitemap.",
                "noindex",
            )
        )
    if not values.get("author_id") and article.content_type != "quotes":
        checks.append(_check("missing_author", "warning", "No author is set.", "author_id"))
    if not values.get("primary_topic_id"):
        checks.append(
            _check("missing_topic", "warning", "No primary topic is set.", "primary_topic_id")
        )
    redirect = db.session.scalar(
        select(Redirect).where(
            Redirect.source_path
            == article_path(values.get("slug") or article.slug, article.content_type),
            Redirect.is_active.is_(True),
        )
    )
    if redirect:
        checks.append(
            _check(
                "slug_redirected",
                "error",
                f"An active redirect sends this article's URL to {redirect.destination}.",
                "slug",
            )
        )
    if article.content_type == "quotes":
        checks.extend(quote_quality_checks(article, body))
    return checks


# ---- quote collections: editorial quality checks ---------------------------------------------

_ATTRIBUTION = re.compile(r"\s[—–-]{1,2}\s*\S.{0,120}$")


def _quote_key(item: str) -> str:
    """A quote's words for duplicate checks (no formatting, attribution or punctuation)."""
    text = _ATTRIBUTION.sub("", strip_inline_links(item))
    return " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())


def quote_quality_checks(article: Article, body: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The editorial checklist for a quote collection, shown with the SEO checks.

    Guidance for a helpful, original page (not a word count): an introduction, the
    editor's own reflections, attributions, continuous numbering, image rights and
    duplicate quotes. Nothing here blocks publishing.
    """
    checks: list[dict[str, Any]] = []
    lists = [(i, b) for i, b in enumerate(body) if b.get("type") == "list" and b.get("ordered")]
    items = [item for _, b in lists for item in b.get("items") or []]
    if not lists:
        return [
            _check(
                "quotes_missing",
                "warning",
                "Add the quotes as a numbered list (they are numbered on the page).",
                "body",
            )
        ]
    first = lists[0][0]
    if not any(b.get("type") == "paragraph" for b in body[:first]):
        checks.append(
            _check(
                "quotes_introduction",
                "warning",
                "Start with an original introduction before the quotes: why they matter and "
                "how readers can use them.",
                "body",
            )
        )
    commentary = [
        b
        for i, b in enumerate(body)
        if i > first
        and b.get("type")
        in ("paragraph", "callout", "heading", "key_points", "example", "exercise")
    ]
    if not commentary:
        checks.append(
            _check(
                "quotes_commentary",
                "warning",
                "Add your own reflections or practical lessons between or after the quotes; a "
                "list of quotes alone gives readers little that is new.",
                "body",
            )
        )
    unattributed = [i for i in items if not _ATTRIBUTION.search(strip_inline_links(i))]
    if unattributed:
        checks.append(
            _check(
                "quotes_attribution",
                "info",
                f"{len(unattributed)} of {len(items)} quotes have no attribution. End each "
                "quote with “— Name” (or “— Unknown”) and check the wording against a "
                "reliable source.",
                "body",
            )
        )
    for n, (_, block) in enumerate(lists[1:], start=2):
        if not block.get("start"):
            checks.append(
                _check(
                    "quotes_numbering",
                    "info",
                    f"Numbered list {n} starts again at 1. If it continues the quotes above, "
                    "use “Continue numbering” in the editor.",
                    "body",
                )
            )
            break
    keys = [_quote_key(i) for i in items if _quote_key(i)]
    repeated = len(keys) - len(set(keys))
    if repeated:
        checks.append(
            _check(
                "quotes_repeated",
                "warning",
                f"{repeated} quote(s) appear more than once in this collection.",
                "body",
            )
        )
    elsewhere: dict[str, int] = {}
    own = set(keys)
    for other in db.session.scalars(
        select(Article).where(
            Article.content_type == "quotes",
            Article.id != (article.id or 0),
            Article.status != "archived",
        )
    ):
        shared = own & {
            _quote_key(i)
            for b in other.body or []
            if b.get("type") == "list"
            for i in b.get("items") or []
        }
        if shared:
            elsewhere[other.title] = len(shared)
    if elsewhere:
        names = ", ".join(f"“{t}” ({n})" for t, n in sorted(elsewhere.items())[:3])
        checks.append(
            _check(
                "quotes_duplicate_content",
                "info",
                f"Some quotes also appear in other collections: {names}. Make sure this "
                "collection offers readers something new.",
                "body",
            )
        )
    ids = media_ids(body)
    if ids:
        missing = [
            a
            for a in db.session.scalars(select(MediaAsset).where(MediaAsset.id.in_(ids)))
            if not (a.credit or "").strip() and not a.source_url
        ]
        if missing:
            checks.append(
                _check(
                    "quotes_image_rights",
                    "warning",
                    f"{len(missing)} image(s) have no credit or source in the Media Library. "
                    "Confirm you may use them (your own design, licensed or public domain) and "
                    "record the credit.",
                    "body",
                )
            )
    return checks


def check_article(article: Article) -> dict[str, Any]:
    from .admin.revisions import working_values

    values = working_values(article)
    checks = check_values(article, values)
    title = (values.get("seo_title") or values.get("title") or "").strip()
    description = (values.get("meta_description") or values.get("excerpt") or "").strip()
    return {
        "checks": checks,
        "counts": {
            s: sum(c["severity"] == s for c in checks) for s in ("error", "warning", "info")
        },
        "preview": {
            "title": title,
            "url": article_url(values.get("slug") or article.slug, article.content_type),
            "description": description,
            "social_title": (values.get("social_title") or title),
            "social_description": (values.get("social_description") or description),
            "indexable": not values.get("noindex")
            and (
                not values.get("canonical_url")
                or values["canonical_url"].rstrip("/")
                == article_url(values.get("slug") or article.slug, article.content_type)
            ),
        },
    }


def slug_status(slug: str, exclude_id: int | None) -> dict[str, Any]:
    from ..utils.validation import SLUG_RE

    if not SLUG_RE.match(slug):
        return {"slug": slug, "valid": False, "available": False}
    taken = db.session.scalar(
        select(Article.id).where(Article.slug == slug, Article.id != (exclude_id or 0))
    )
    redirected = db.session.scalar(
        select(Redirect.destination).where(
            Redirect.source_path == article_path(slug), Redirect.is_active.is_(True)
        )
    )
    return {
        "slug": slug,
        "valid": True,
        "available": taken is None,
        "redirect_destination": redirected,
    }


# ---- CMS pages ---------------------------------------------------------------------------


def check_page_document(doc: dict[str, Any], *, is_home: bool = False) -> list[dict[str, Any]]:
    """Practical, non-blocking SEO checks for a CMS page document."""
    meta = doc.get("page") or {}
    checks: list[dict[str, Any]] = []
    title = meta.get("seo_title") or meta.get("title") or ""
    if not meta.get("seo_title") and not is_home:
        checks.append(
            _check(
                "missing_seo_title", "info", "No SEO title: the page title is used.", "seo_title"
            )
        )
    if len(title) > 60:
        checks.append(
            _check(
                "long_title",
                "info",
                "The title may be shortened in search results (over about 60 characters).",
                "seo_title",
            )
        )
    description = meta.get("meta_description") or ""
    if not description:
        checks.append(
            _check(
                "missing_meta_description",
                "warning",
                "Add a meta description so search results show a helpful summary.",
                "meta_description",
            )
        )
    elif len(description) < 70 or len(description) > 160:
        checks.append(
            _check(
                "description_length",
                "info",
                "Meta descriptions of roughly 70–160 characters display best.",
                "meta_description",
            )
        )
    if meta.get("noindex"):
        checks.append(_check("noindex", "info", "Hidden from search engines (noindex).", "noindex"))
    visible = [s for s in doc.get("sections", []) if s.get("is_visible", True)]
    headings = [s for s in visible if s.get("section_type") in ("hero", "page_header")]
    if not headings and not is_home:
        checks.append(
            _check(
                "missing_h1",
                "warning",
                "Start the page with a page header or hero so it has a main heading.",
                "sections",
            )
        )
    hrefs = []
    for s in visible:
        content = s.get("content") or {}
        for value in content.values():
            if isinstance(value, dict) and value.get("url", "").startswith("/"):
                hrefs.append(value["url"])
    for href in broken_links(hrefs):
        checks.append(
            _check(
                "broken_internal_link",
                "warning",
                f"{href} does not point to a published page.",
                "sections",
            )
        )
    return checks


def page_issues(limit: int = 50) -> list[dict[str, Any]]:
    rows = []
    for page in db.session.scalars(
        select(Page).where(Page.status == "published").order_by(Page.title)
    ):
        checks = check_page_document(page.published_snapshot or {}, is_home=page.slug == "home")
        issues = [c for c in checks if c["severity"] in ("error", "warning")]
        if issues:
            rows.append(
                {"id": page.id, "title": page.title, "path": page.published_path, "issues": issues}
            )
    return rows[:limit]


# ---- dashboard ---------------------------------------------------------------------------


def overview(limit: int = 50) -> dict[str, Any]:
    published = db.session.scalars(
        select(Article)
        .where(Article.status == "published", Article.content_type == "article")
        .order_by(Article.title)
    ).all()
    known = _known_paths()
    rows = []
    totals = {
        "missing_seo_title": 0,
        "missing_meta_description": 0,
        "featured_alt_missing": 0,
        "missing_featured_image": 0,
        "noindex": 0,
        "broken_internal_link": 0,
        "external_canonical": 0,
    }
    for article in published:
        from .admin.revisions import content_values

        checks = check_values(article, content_values(article), known)
        codes = {c["code"] for c in checks}
        for code in totals:
            if code in codes:
                totals[code] += 1
        issues = [c for c in checks if c["severity"] in ("error", "warning")]
        if issues:
            rows.append(
                {
                    "id": article.id,
                    "title": article.title,
                    "slug": article.slug,
                    "issues": issues,
                }
            )
    page_rows = page_issues()
    redirect_count = db.session.scalar(select(func.count(Redirect.id))) or 0
    active_redirects = (
        db.session.scalar(select(func.count(Redirect.id)).where(Redirect.is_active.is_(True))) or 0
    )
    entries = sitemap_entries()
    status = publication_service.status()
    return {
        "published_articles": len(published),
        "totals": totals,
        "articles_with_issues": rows[:limit],
        "articles_with_issues_total": len(rows),
        "pages_with_issues": page_rows,
        "redirects": {"total": redirect_count, "active": active_redirects},
        "sitemap": {
            "urls": len(entries),
            "articles": sum(1 for e in entries if e["type"] == "article"),
            "pages": sum(1 for e in entries if e["type"] == "page"),
            "images": sum(len(e.get("images", [])) for e in entries),
            "indexing_enabled_in_build": status.get("indexing_enabled"),
        },
        "build": status,
        "generated_at": iso(datetime.now(UTC)),
    }


# ---- sitemap ---------------------------------------------------------------------------


def _absolute(url: str) -> str:
    return url if urlparse(url).scheme else f"{_site()}{url}"


def _image_entries(article: Article) -> list[dict[str, str]]:
    images = []
    seen = set()
    assets = [article.featured_image] if article.featured_image else []
    ids = media_ids(article.body or [])
    if ids:
        assets += list(db.session.scalars(select(MediaAsset).where(MediaAsset.id.in_(ids))))
    for asset in assets:
        if asset is None or asset.id in seen or not asset.public_url:
            continue
        seen.add(asset.id)
        image = asset.as_image() or {}
        entry = {"loc": _absolute(image.get("src") or asset.public_url)}
        if asset.title or asset.alt_text:
            entry["title"] = asset.title or asset.alt_text
        if asset.caption:
            entry["caption"] = asset.caption
        images.append(entry)
    return images


def _page_images(snapshot: dict[str, Any]) -> list[dict[str, str]]:
    from .admin.media_admin import _deep_media_ids

    ids = set()
    for section in snapshot.get("sections", []):
        if section.get("is_visible", True):
            ids |= _deep_media_ids(section.get("content"))
    images, assets = [], []
    if ids:
        assets = db.session.scalars(
            select(MediaAsset).where(MediaAsset.id.in_(ids), MediaAsset.status == "active")
        ).all()
    for asset in assets:
        if asset.visibility != "public" or not asset.public_url:
            continue
        image = asset.as_image() or {}
        entry = {"loc": _absolute(image.get("src") or asset.public_url)}
        if asset.title or asset.alt_text:
            entry["title"] = asset.title or asset.alt_text
        images.append(entry)
    return images


def sitemap_entries() -> list[dict[str, Any]]:
    """Indexable public URLs only: no drafts, archived, noindex or canonicalised pages."""
    from .settings_service import get_values

    settings = get_values()
    excluded = set((settings.get("seo.sitemap_exclude") or "").splitlines())
    # A path with an active redirect (e.g. a migrated legacy URL) is never canonical.
    excluded |= set(
        db.session.scalars(select(Redirect.source_path).where(Redirect.is_active.is_(True)))
    )
    live = {
        p.published_path: p
        for p in db.session.scalars(
            select(Page).where(Page.status == "published", Page.published_path.is_not(None))
        )
    }
    entries: list[dict[str, Any]] = []

    def page_entry(page: Page, path: str, priority: float, changefreq: str) -> dict | None:
        snap = (page.published_snapshot or {}).get("page") or {}
        canonical = (snap.get("canonical_url") or "").rstrip("/")
        if snap.get("noindex") or (canonical and canonical != f"{_site()}{path}".rstrip("/")):
            return None
        if pending_legal_review((page.published_snapshot or {}).get("sections")):
            return None  # a legal document still pending review is never listed
        return {
            "type": "page",
            "path": path,
            "priority": priority,
            "changefreq": changefreq,
            "lastmod": iso(page.published_at),
            "images": _page_images(page.published_snapshot or {}),
        }

    from .partnerships.media_kit import PUBLISHED_KEY

    media_kit_live = db.session.get(SiteSetting, PUBLISHED_KEY) is not None
    for path, priority, changefreq in STATIC_PATHS:
        if path in excluded:
            continue
        if path == "/advertise" and not media_kit_live and path not in live:
            continue  # nothing to index until the media kit is published
        if path == "/authors" and not _has_author_pages():
            continue  # the authors index only lists writers who have a page
        if path == "/courses" and path not in live and not _has_published_courses():
            continue  # an empty course listing is noindex until the first course is published
        page = live.pop(path, None)
        if page is not None:
            entry = page_entry(page, path, priority, changefreq)
            if entry:
                entries.append(entry)
            continue
        if path in BUILT_IN_PENDING_LEGAL:
            continue  # the built-in legal page is a draft pending review (noindex)
        entries.append(
            {"type": "page", "path": path, "priority": priority, "changefreq": changefreq}
        )
    for path, page in sorted(live.items()):
        if path in excluded:
            continue
        # A policy page is listed only once its CMS page is published and indexable; the
        # built-in draft never is.
        entry = (
            page_entry(page, path, 0.2, "yearly")
            if path in POLICY_PATHS
            else page_entry(page, path, 0.6, "monthly")
        )
        if entry:
            entries.append(entry)
    from .article_service import published_filter

    topics = (
        db.session.scalars(
            select(Topic).where(Topic.status == "active").order_by(Topic.display_order, Topic.name)
        )
        if settings.get("seo.sitemap_include_topics") is not False
        else []
    )
    for topic in topics:
        if f"/topics/{topic.slug}" in excluded:
            continue
        entries.append(
            {
                "type": "topic",
                "path": f"/topics/{topic.slug}",
                "priority": 0.7,
                "changefreq": "weekly",
                "lastmod": iso(topic.updated_at),
            }
        )
    for article in db.session.scalars(
        select(Article).where(published_filter()).order_by(Article.published_at.desc())
    ):
        own = article_url(article.slug)
        if article_path(article.slug) in excluded:
            continue
        if article.noindex or (article.canonical_url and article.canonical_url.rstrip("/") != own):
            continue
        entries.append(
            {
                "type": "article",
                "path": article_path(article.slug),
                "priority": 0.8,
                "changefreq": "monthly",
                # Publication, or the last material update (not every database save).
                "lastmod": iso(
                    max(article.content_modified_at or article.published_at, article.published_at)
                ),
                "images": _image_entries(article),
            }
        )
    entries.extend(_quote_entries(excluded))
    from .article_service import authors_with_pages

    for author, _count in authors_with_pages():
        path = f"/authors/{author.slug}"
        if path not in excluded:
            entries.append(
                {"type": "author", "path": path, "priority": 0.4, "changefreq": "monthly"}
            )
    entries.extend(_shop_entries(excluded))
    entries.extend(_course_entries(excluded))
    entries.extend(_learning_path_entries(excluded))
    entries.extend(_quote_library_entries(excluded))
    return entries


def _quote_entries(excluded: set[str]) -> list[dict[str, Any]]:
    """Published quote collections that are indexable (not noindex, own canonical), plus
    the /quotes landing page once at least one is. Collections start as noindex."""
    from .article_service import quotes_published_filter

    entries = []
    for collection in db.session.scalars(
        select(Article).where(quotes_published_filter()).order_by(Article.published_at.desc())
    ):
        path = article_path(collection.slug, "quotes")
        own = article_url(collection.slug, "quotes")
        if path in excluded or collection.noindex:
            continue
        if collection.canonical_url and collection.canonical_url.rstrip("/") != own:
            continue
        entries.append(
            {
                "type": "quotes",
                "path": path,
                "priority": 0.7,
                "changefreq": "monthly",
                "lastmod": iso(
                    max(
                        collection.content_modified_at or collection.published_at,
                        collection.published_at,
                    )
                ),
                "images": _image_entries(collection),
            }
        )
    if entries and "/quotes" not in excluded:
        entries.insert(
            0, {"type": "page", "path": "/quotes", "priority": 0.7, "changefreq": "weekly"}
        )
    return entries


def _has_published_courses() -> bool:
    from .courses.public import published_count

    return published_count() > 0


def _has_author_pages() -> bool:
    from .article_service import authors_with_pages

    return bool(authors_with_pages())


def _course_entries(excluded: set[str]) -> list[dict[str, Any]]:
    """Published, indexable course pages (lessons and learner pages are never listed)."""
    from ..models import Course

    entries = []
    for course in db.session.scalars(
        select(Course).where(Course.status == "published", Course.noindex.is_(False))
    ):
        path = f"/courses/{course.slug}"
        if path in excluded:
            continue
        images = []
        asset = db.session.get(MediaAsset, course.cover_media_id) if course.cover_media_id else None
        if asset is not None and asset.visibility == "public" and asset.status != "archived":
            image = asset.as_image() or {}
            images.append({"loc": _absolute(image.get("src") or asset.public_url)})
        entries.append(
            {
                "type": "course",
                "path": path,
                "priority": 0.7,
                "changefreq": "weekly",
                "lastmod": iso(course.updated_at),
                "images": images,
            }
        )
    return entries


def _quote_library_entries(excluded: set[str]) -> list[dict[str, Any]]:
    """Approved, non-empty quote category pages; individual quote pages only when an
    editor approved them for indexing; /affirmations once affirmations are published."""
    from ..models import Quote
    from .quotes.library import live_condition
    from .quotes.public import indexable_quote_entries
    from .quotes.terms import sitemap_entries as term_entries

    entries = [e for e in term_entries() + indexable_quote_entries() if e["path"] not in excluded]
    has_affirmations = db.session.scalar(
        select(Quote.id).where(live_condition(), Quote.content_type == "affirmation").limit(1)
    )
    if has_affirmations and "/affirmations" not in excluded:
        entries.append(
            {"type": "page", "path": "/affirmations", "priority": 0.6, "changefreq": "daily"}
        )
    return entries


def _learning_path_entries(excluded: set[str]) -> list[dict[str, Any]]:
    """Published, indexable learning paths, plus the directory once one exists."""
    from ..models import LearningPath

    paths = db.session.scalars(
        select(LearningPath).where(
            LearningPath.status == "published", LearningPath.noindex.is_(False)
        )
    ).all()
    entries = []
    if paths and "/learning-paths" not in excluded:
        entries.append(
            {"type": "page", "path": "/learning-paths", "priority": 0.6, "changefreq": "weekly"}
        )
    for path in paths:
        url = f"/learning-paths/{path.slug}"
        if url in excluded:
            continue
        images = []
        asset = db.session.get(MediaAsset, path.cover_media_id) if path.cover_media_id else None
        if asset is not None and asset.visibility == "public" and asset.status != "archived":
            image = asset.as_image() or {}
            images.append({"loc": _absolute(image.get("src") or asset.public_url)})
        entries.append(
            {
                "type": "learning_path",
                "path": url,
                "priority": 0.7,
                "changefreq": "weekly",
                "lastmod": iso(path.updated_at),
                "images": images,
            }
        )
    return entries


def _shop_entries(excluded: set[str]) -> list[dict[str, Any]]:
    """Published, indexable products and active collections that contain them."""
    from ..models import ProductCollection
    from .commerce.catalogue import published_products

    entries = []
    live_ids = set()
    for product in published_products():
        doc = product.published_snapshot or {}
        path = f"/shop/{product.published_slug}"
        live_ids.add(product.id)
        if doc.get("noindex") or path in excluded:
            continue
        images = []
        if doc.get("cover_media_id"):
            asset = db.session.get(MediaAsset, doc["cover_media_id"])
            if asset is not None and asset.visibility == "public" and asset.status != "archived":
                image = asset.as_image() or {}
                entry = {"loc": _absolute(image.get("src") or asset.public_url)}
                if asset.alt_text or asset.title:
                    entry["title"] = asset.title or asset.alt_text
                images.append(entry)
        entries.append(
            {
                "type": "product",
                "path": path,
                "priority": 0.7,
                "changefreq": "weekly",
                "lastmod": iso(product.published_at),
                "images": images,
            }
        )
    for collection in db.session.scalars(
        select(ProductCollection).where(ProductCollection.is_active.is_(True))
    ):
        path = f"/shop/collections/{collection.slug}"
        if path in excluded or not any(i.product_id in live_ids for i in collection.items):
            continue
        entries.append(
            {
                "type": "collection",
                "path": path,
                "priority": 0.6,
                "changefreq": "weekly",
                "lastmod": iso(collection.updated_at),
            }
        )
    return entries
