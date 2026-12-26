"""The structured quote library: validation, editing, review, publishing and revisions.

Permissions reuse the article permissions (quote collections are articles already), so no
new roles or permission sync is needed:

- view ``articles.view`` · create ``articles.create`` · edit ``articles.edit_any`` (or
  ``articles.edit_own`` for one's own drafts) · submit ``articles.submit_review`` ·
  approve ``articles.approve`` · publish ``articles.publish`` · unpublish
  ``articles.unpublish`` · archive ``articles.archive`` · delete ``articles.delete`` ·
  indexing of individual quote pages ``seo.manage``.

Editorial rules (enforced here, not only in the UI):

- Authors and sources are never invented. A quote without an author is "Author unknown";
  original TPA writing is attributed to Think Positive Always.
- "Public domain (verified)" is accepted only for a verified attribution.
- Publishing needs editorial approval, and a third-party quote also needs a reviewed
  attribution and an established rights status.
- Downloads and social sharing are effective only when the rights permit them (see
  ``usage_permissions``), whatever the switches say.
"""

from __future__ import annotations

import re
import secrets
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import and_, func, or_, select

from ...auth.permissions import Permission as P
from ...auth.rbac import effective_permissions
from ...extensions import db
from ...models import (
    CollectionQuote,
    DailyQuote,
    MediaAsset,
    Quote,
    QuoteImage,
    QuoteLink,
    QuoteRevision,
    QuoteTerm,
    Tag,
    User,
)
from ...models.quotes import (
    APPROVAL_STATUSES,
    AUTHOR_DESIGNATIONS,
    LINK_TARGET_TYPES,
    QUOTE_STATUSES,
    QUOTE_TYPES,
    RIGHTS_STATUSES,
    VERIFICATION_STATUSES,
)
from ...utils.errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from ...utils.validation import SLUG_RE, plain_text_problem
from .. import audit_service
from ..publication_service import record_public_change
from ..serializers import iso
from . import text as qtext

TPA_NAME = "Think Positive Always"
MAX_TEXT = 1200
MAX_TERMS = 30
MAX_TAGS = 30
MAX_LINKS = 12
MAX_HASHTAGS = 30
AFFIRMATION_TYPES = ("affirmation",)
# Content types that are house writing by default (attributed to TPA unless stated).
HOUSE_TYPES = (
    "tpa_original",
    "affirmation",
    "daily_reminder",
    "reflection",
    "journal_prompt",
    "encouragement",
    "message",
)
TYPE_LABELS = {
    "tpa_original": "Original TPA quote",
    "attributed": "Attributed quotation",
    "affirmation": "Affirmation",
    "daily_reminder": "Daily reminder",
    "reflection": "Personal reflection",
    "journal_prompt": "Journal prompt",
    "encouragement": "Words of encouragement",
    "message": "Short inspirational message",
}
DOWNLOAD_RIGHTS = (
    "tpa_original",
    "licensed",
    "permission_granted",
    "public_domain_verified",
    "attribution_required",
)
_HASHTAG = re.compile(r"^#?[A-Za-z0-9_]{1,60}$")
_LANG = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$")
_SOURCE_DATE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$|^c\. ?\d{3,4}$|^\d{1,4}s$")
# Field edits that need a fresh editorial review (unless the editor can approve).
REVIEW_FIELDS = {
    "text",
    "author_name",
    "author_designation",
    "attribution",
    "source_title",
    "source_url",
    "rights_status",
    "verification_status",
}
EDIT_FIELDS = (
    "text",
    "title",
    "content_type",
    "language",
    "author_name",
    "author_designation",
    "attribution",
    "source_title",
    "source_url",
    "source_date",
    "editorial_notes",
    "verification_status",
    "verification_notes",
    "rights_status",
    "is_featured",
    "daily_eligible",
    "allow_social",
    "allow_downloads",
    "reflection",
    "journal_prompt",
    "image_id",
    "image_alt",
    "audio_url",
    "audio_transcript",
    "social_caption",
    "hashtags",
    "slug",
    "external_id",
)


def _now() -> datetime:
    return datetime.now(UTC)


# ---- permissions -----------------------------------------------------------------------


def can(actor: User) -> dict[str, bool]:
    granted = effective_permissions(actor)
    return {
        "view": P.ARTICLES_VIEW.value in granted,
        "create": P.ARTICLES_CREATE.value in granted,
        "edit": P.ARTICLES_EDIT_ANY.value in granted,
        "edit_own": P.ARTICLES_EDIT_OWN.value in granted,
        "submit": P.ARTICLES_SUBMIT_REVIEW.value in granted,
        "approve": P.ARTICLES_APPROVE.value in granted,
        "publish": P.ARTICLES_PUBLISH.value in granted,
        "unpublish": P.ARTICLES_UNPUBLISH.value in granted,
        "archive": P.ARTICLES_ARCHIVE.value in granted,
        "delete": P.ARTICLES_DELETE.value in granted,
        "revisions": P.ARTICLES_VIEW_REVISIONS.value in granted,
        "restore": P.ARTICLES_RESTORE_REVISIONS.value in granted,
        "taxonomy": P.TOPICS_MANAGE.value in granted,
        "seo": P.SEO_MANAGE.value in granted,
        "media": P.MEDIA_UPLOAD.value in granted,
        "social": P.SOCIAL_PUBLISH.value in granted,
        "analytics": P.ANALYTICS_VIEW.value in granted,
    }


def require(actor: User, key: str, message: str | None = None) -> None:
    if not can(actor).get(key):
        raise ForbiddenError(message or "You don't have permission to do that with quotes.")


def can_edit(actor: User, quote: Quote) -> bool:
    perms = can(actor)
    return perms["edit"] or (
        perms["edit_own"]
        and quote.created_by_id == actor.id
        and quote.status in ("draft", "in_review")
    )


def get_quote(quote_id: int) -> Quote:
    quote = db.session.get(Quote, quote_id)
    if quote is None:
        raise NotFoundError("Quote not found.")
    return quote


def find(ref: str) -> Quote | None:
    """A quote by ``id:<n>``, ``ext:<external id>``, public id or slug."""
    ref = (ref or "").strip()
    if ref.startswith("id:") and ref[3:].isdigit():
        return db.session.get(Quote, int(ref[3:]))
    if ref.startswith("ext:"):
        return db.session.scalar(select(Quote).where(Quote.external_id == ref[4:]))
    return db.session.scalar(select(Quote).where(or_(Quote.slug == ref, Quote.public_id == ref)))


# ---- presentation ----------------------------------------------------------------------


def is_house(quote: Quote) -> bool:
    return quote.author_designation == "tpa"


def is_third_party(quote: Quote) -> bool:
    return not is_house(quote)


def attribution_line(quote: Quote) -> str:
    """The public attribution, never invented."""
    if quote.author_designation == "tpa":
        return TPA_NAME
    name = (quote.author_name or "").strip()
    if not name or quote.author_designation == "unknown":
        return "Author unknown"
    if quote.author_designation == "disputed":
        return f"Often attributed to {name}"
    if quote.author_designation == "attributed":
        return f"Attributed to {name}"
    return name


def usage_permissions(quote: Quote) -> dict[str, bool]:
    """What the rights and review state actually permit (switches can only narrow it)."""
    approved = quote.approval_status == "approved"
    # Graphics and social posts spread a quote further than a page does, so a disputed
    # attribution never qualifies (it can still be shown, labelled, on the site).
    reviewed = is_house(quote) or quote.verification_status in ("verified", "not_applicable")
    rights_ok = quote.rights_status in DOWNLOAD_RIGHTS and reviewed and approved
    return {
        "downloads": bool(quote.allow_downloads and rights_ok),
        "social": bool(quote.allow_social and rights_ok),
        "attribution_required": quote.rights_status in ("attribution_required", "licensed")
        or is_third_party(quote),
    }


def publish_problems(quote: Quote) -> list[str]:
    problems = []
    if not quote.text.strip():
        problems.append("The quote has no text.")
    if quote.approval_status != "approved":
        problems.append("Editorial approval is needed before publishing.")
    if is_third_party(quote):
        if quote.verification_status == "unverified":
            problems.append("Review the attribution (verification status) before publishing.")
        if quote.rights_status == "not_established":
            problems.append("Record the usage rights before publishing a third-party quote.")
    from .collections import placeholder_problem

    if placeholder := placeholder_problem(quote.text, quote.title, quote.reflection):
        problems.append(placeholder)
    return problems


def live_condition(now: datetime | None = None):
    """The one rule for what the public may see: published, approved, due, and (for
    third-party quotes) reviewed with rights recorded. Every public query uses it."""
    now = now or _now()
    return and_(
        Quote.status == "published",
        Quote.approval_status == "approved",
        or_(Quote.published_at.is_(None), Quote.published_at <= now),
        or_(
            Quote.author_designation == "tpa",
            and_(
                Quote.verification_status != "unverified",
                Quote.rights_status != "not_established",
            ),
        ),
    )


def is_live(quote: Quote | None, now: datetime | None = None) -> bool:
    if quote is None or quote.status != "published" or quote.approval_status != "approved":
        return False
    if quote.published_at is not None and quote.published_at > (now or _now()):
        return False
    return is_house(quote) or (
        quote.verification_status != "unverified" and quote.rights_status != "not_established"
    )


def term_refs(quote: Quote, kind: str | None = None) -> list[dict[str, Any]]:
    return [
        {"id": t.id, "kind": t.kind, "slug": t.slug, "name": t.name}
        for t in sorted(quote.terms, key=lambda t: (t.kind, t.position, t.name))
        if kind is None or t.kind == kind
    ]


def summary(quote: Quote) -> dict[str, Any]:
    return {
        "id": quote.id,
        "public_id": quote.public_id,
        "slug": quote.slug,
        "text": quote.text,
        "title": quote.title,
        "content_type": quote.content_type,
        "type_label": TYPE_LABELS[quote.content_type],
        "author_name": quote.author_name,
        "author_designation": quote.author_designation,
        "attribution_line": attribution_line(quote),
        "status": quote.status,
        "approval_status": quote.approval_status,
        "verification_status": quote.verification_status,
        "rights_status": quote.rights_status,
        "is_featured": quote.is_featured,
        "daily_eligible": quote.daily_eligible,
        "published_at": iso(quote.published_at),
        "updated_at": iso(quote.updated_at),
        "terms": term_refs(quote),
        "image": quote.image.as_image() if quote.image else None,
        "usage": usage_permissions(quote),
    }


def detail(quote: Quote, actor: User) -> dict[str, Any]:
    data = summary(quote)
    data.update(
        {field: getattr(quote, field) for field in EDIT_FIELDS if field not in ("slug", "hashtags")}
    )
    data.update(
        hashtags=list(quote.hashtags or []),
        indexable=quote.indexable,
        lock_version=quote.lock_version,
        tags=[{"id": t.id, "name": t.name} for t in quote.tags],
        term_ids=[t.id for t in quote.terms],
        tag_ids=[t.id for t in quote.tags],
        reviewer=quote.reviewer.display_name if quote.reviewer else None,
        reviewed_at=iso(quote.reviewed_at),
        first_published_at=iso(quote.first_published_at),
        archived_at=iso(quote.archived_at),
        created_at=iso(quote.created_at),
        publish_problems=publish_problems(quote),
        duplicates=duplicates(quote.text, exclude_id=quote.id),
        collections=collections_of(quote.id),
        links=_describe_links(links_of("quote", quote.id)),
        images=[
            {
                "media_id": qi.media_asset_id,
                "size_key": qi.size_key,
                "width": qi.width,
                "height": qi.height,
                "template": qi.template_name,
                "image": qi.media_asset.as_image() if qi.media_asset else None,
                "url": qi.media_asset.public_url if qi.media_asset else None,
                "created_at": iso(qi.created_at),
                "withheld": qi.withheld_at is not None,
                "withheld_reason": qi.withheld_reason,
            }
            for qi in db.session.scalars(
                select(QuoteImage)
                .where(QuoteImage.quote_id == quote.id)
                .order_by(QuoteImage.created_at.desc())
                .limit(50)
            )
        ],
        daily=[
            {"kind": d.kind, "day": d.day.isoformat()}
            for d in db.session.scalars(
                select(DailyQuote).where(DailyQuote.quote_id == quote.id).order_by(DailyQuote.day)
            )
        ],
        permalink=f"/quotes/q/{quote.slug}",
        live=is_live(quote),
        pending_changes=quote.pending_changes or None,
        pending_by=quote_pending_by(quote),
        pending_at=iso(quote.pending_at),
        can={
            **can(actor),
            "edit_this": can_edit(actor, quote),
        },
    )
    return data


def quote_pending_by(quote: Quote) -> str | None:
    if not quote.pending_by_id:
        return None
    user = db.session.get(User, quote.pending_by_id)
    return user.display_name if user else None


def collections_of(quote_id: int) -> list[dict[str, Any]]:
    from ...models import Article

    rows = db.session.execute(
        select(Article.id, Article.title, Article.slug, Article.status, CollectionQuote.source)
        .join(CollectionQuote, CollectionQuote.collection_id == Article.id)
        .where(CollectionQuote.quote_id == quote_id)
        .order_by(Article.title)
    )
    return [
        {"id": i, "title": t, "slug": s, "status": st, "source": src} for i, t, s, st, src in rows
    ]


# ---- duplicates ------------------------------------------------------------------------


def duplicates(text: str, *, exclude_id: int | None = None, limit: int = 10) -> dict[str, Any]:
    """Exact duplicates (same normalised text) and potential near-duplicates."""
    if not (text or "").strip():
        return {"exact": [], "near": []}
    fp = qtext.fingerprint(text)
    exact_q = select(Quote).where(Quote.fingerprint == fp)
    if exclude_id:
        exact_q = exact_q.where(Quote.id != exclude_id)
    exact = list(db.session.scalars(exact_q.limit(limit)))
    near = near_duplicates(text, exclude_ids={exclude_id, *(q.id for q in exact)}, limit=limit)
    return {
        "exact": [_dup(q) for q in exact],
        "near": [_dup(q) | {"distance": d} for q, d in near],
    }


def _dup(quote: Quote) -> dict[str, Any]:
    return {
        "id": quote.id,
        "text": quote.text[:200],
        "attribution_line": attribution_line(quote),
        "status": quote.status,
        "verified": quote.verification_status == "verified",
    }


def near_duplicates(
    text: str, *, exclude_ids: set[int | None] | None = None, limit: int = 10
) -> list[tuple[Quote, int]]:
    """Quotes whose SimHash is within ``NEAR_DISTANCE`` bits (one indexed scan of two
    integer columns; a few milliseconds for tens of thousands of quotes)."""
    target = qtext.simhash(text)
    fp = qtext.fingerprint(text)
    exclude = {i for i in (exclude_ids or set()) if i}
    hits = []
    for qid, h, other_fp in db.session.execute(select(Quote.id, Quote.simhash, Quote.fingerprint)):
        if qid in exclude or other_fp == fp:
            continue
        d = qtext.distance(target, h)
        if d <= qtext.NEAR_DISTANCE:
            hits.append((d, qid))
    hits.sort()
    found = []
    for d, qid in hits[:limit]:
        quote = db.session.get(Quote, qid)
        if quote is not None:
            found.append((quote, d))
    return found


# ---- validation ------------------------------------------------------------------------


def _str(data, field, limit, errors, *, required=False, multiline=False) -> str:
    value = data.get(field)
    if value is None:
        value = ""
    if not isinstance(value, str):
        errors.setdefault(field, []).append("Must be text.")
        return ""
    value = value.strip() if multiline else re.sub(r"\s+", " ", value).strip()
    if required and not value:
        errors.setdefault(field, []).append("Required.")
    if len(value) > limit:
        errors.setdefault(field, []).append(f"At most {limit} characters.")
    if value and (problem := plain_text_problem(value)):
        errors.setdefault(field, []).append(problem)
    return value


def _bool(data, field, errors) -> bool:
    value = data.get(field)
    if not isinstance(value, bool):
        errors.setdefault(field, []).append("Must be true or false.")
        return False
    return value


def _choice(data, field, choices, errors) -> str:
    value = data.get(field)
    if value not in choices:
        errors.setdefault(field, []).append("Choose one of: " + ", ".join(choices) + ".")
    return value


def safe_url(value: str) -> str | None:
    """A problem with a source or audio URL, or None (http(s) or a site path only)."""
    if value.startswith("/") and not value.startswith("//"):
        return None if re.fullmatch(r"/[A-Za-z0-9\-._~/%]*", value) else "Not a valid site path."
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or parsed.username:
        return "Use an http(s) address."
    if any(c in value for c in "<>\"' \\") or len(value) > 1000:
        return "Not a valid address."
    return None


def clean(data: dict[str, Any], quote: Quote | None = None) -> tuple[dict[str, Any], list[str]]:
    """Validated field values (only the fields present in ``data``) and warnings."""
    if not isinstance(data, dict):
        raise ValidationError("Send a JSON object.")
    errors: dict[str, list[str]] = {}
    warnings: list[str] = []
    out: dict[str, Any] = {}
    current = {f: getattr(quote, f) for f in EDIT_FIELDS} if quote else {}
    for field in data:
        if field not in (*EDIT_FIELDS, "term_ids", "tag_ids", "links", "indexable", "lock_version"):
            errors.setdefault(field, []).append("Unknown field.")
    if "text" in data or quote is None:
        value = qtext.tidy(_str(data, "text", MAX_TEXT, errors, required=True, multiline=True))
        out["text"] = value
    for field, limit in (
        ("title", 160),
        ("attribution", 300),
        ("source_title", 300),
        ("image_alt", 300),
    ):
        if field in data:
            out[field] = _str(data, field, limit, errors)
    for field, limit in (
        ("editorial_notes", 5000),
        ("verification_notes", 5000),
        ("reflection", 3000),
        ("journal_prompt", 1000),
        ("audio_transcript", 10000),
        ("social_caption", 2200),
    ):
        if field in data:
            out[field] = _str(data, field, limit, errors, multiline=True)
    if "author_name" in data:
        name = _str(data, "author_name", 160, errors)
        out["author_name"] = name or None
    if "content_type" in data or quote is None:
        out["content_type"] = (
            _choice(data, "content_type", QUOTE_TYPES, errors)
            if "content_type" in data
            else "attributed"
        )
    if "author_designation" in data:
        out["author_designation"] = _choice(data, "author_designation", AUTHOR_DESIGNATIONS, errors)
    if "verification_status" in data:
        out["verification_status"] = _choice(
            data, "verification_status", VERIFICATION_STATUSES, errors
        )
    if "rights_status" in data:
        out["rights_status"] = _choice(data, "rights_status", RIGHTS_STATUSES, errors)
    if "language" in data:
        lang = _str(data, "language", 12, errors) or "en"
        if not _LANG.match(lang):
            errors.setdefault("language", []).append("Use a language code such as en or en-GB.")
        out["language"] = lang
    if "source_date" in data:
        sd = _str(data, "source_date", 20, errors)
        if sd and not _SOURCE_DATE.match(sd):
            errors.setdefault("source_date", []).append(
                "Use YYYY, YYYY-MM, YYYY-MM-DD, c. 1850 or 1920s (only when known)."
            )
        out["source_date"] = sd
    for field in ("source_url", "audio_url"):
        if field in data:
            raw = _str(data, field, 1000, errors)
            if raw and (problem := safe_url(raw)):
                errors.setdefault(field, []).append(problem)
            out[field] = raw or None
    for field in ("is_featured", "daily_eligible", "allow_social", "allow_downloads", "indexable"):
        if field in data:
            out[field] = _bool(data, field, errors)
    if "hashtags" in data:
        tags = data["hashtags"]
        if not isinstance(tags, list) or len(tags) > MAX_HASHTAGS:
            errors.setdefault("hashtags", []).append(f"A list of at most {MAX_HASHTAGS} tags.")
            tags = []
        clean_tags = []
        for tag in tags:
            if not isinstance(tag, str) or not _HASHTAG.match(tag.strip()):
                errors.setdefault("hashtags", []).append(f"Not a hashtag: {str(tag)[:40]}")
                continue
            clean_tags.append("#" + tag.strip().lstrip("#"))
        out["hashtags"] = list(dict.fromkeys(clean_tags))
    if "slug" in data:
        slug = _str(data, "slug", 160, errors)
        if slug and not SLUG_RE.match(slug):
            errors.setdefault("slug", []).append("Use lowercase letters, numbers and hyphens.")
        if slug and quote is not None and quote.first_published_at and slug != quote.slug:
            errors.setdefault("slug", []).append(
                "The address of a published quote can't change (shared links would break)."
            )
        if slug and db.session.scalar(
            select(Quote.id).where(Quote.slug == slug, Quote.id != (quote.id if quote else 0))
        ):
            errors.setdefault("slug", []).append("Another quote uses this address.")
        if slug:
            out["slug"] = slug
    if "external_id" in data:
        ext = _str(data, "external_id", 100, errors)
        if ext and not re.fullmatch(r"[A-Za-z0-9._:-]{1,100}", ext):
            errors.setdefault("external_id", []).append(
                "Letters, numbers, dots, colons, hyphens and underscores only."
            )
        if ext and db.session.scalar(
            select(Quote.id).where(Quote.external_id == ext, Quote.id != (quote.id if quote else 0))
        ):
            errors.setdefault("external_id", []).append("Another quote uses this identifier.")
        out["external_id"] = ext or None
    if "image_id" in data:
        raw = data["image_id"]
        if raw in (None, ""):
            out["image_id"] = None
        elif isinstance(raw, int) and not isinstance(raw, bool):
            asset = db.session.get(MediaAsset, raw)
            if asset is None or asset.status != "active" or asset.visibility != "public":
                errors.setdefault("image_id", []).append("Choose an active public image.")
            out["image_id"] = raw
        else:
            errors.setdefault("image_id", []).append("Choose an image from the Media Library.")
    if errors:
        raise ValidationError("Some details need attention.", details=errors)

    # Combined rules on the resulting values.
    merged = {**current, **out}
    ctype = merged.get("content_type") or "attributed"
    designation = merged.get("author_designation")
    if ctype == "tpa_original" or (designation == "tpa"):
        out["author_designation"] = "tpa"
        out["author_name"] = TPA_NAME
        if merged.get("rights_status") in (None, "not_established"):
            out["rights_status"] = "tpa_original"
        if merged.get("verification_status") in (None, "unverified"):
            out["verification_status"] = "not_applicable"
    elif quote is None and "author_designation" not in data:
        # New records: house types without an author are TPA writing; others need a name
        # or are "unknown" (never invented).
        if not merged.get("author_name"):
            if ctype in HOUSE_TYPES:
                out["author_designation"] = "tpa"
                out["author_name"] = TPA_NAME
                out.setdefault("rights_status", "tpa_original")
                out.setdefault("verification_status", "not_applicable")
            else:
                out["author_designation"] = "unknown"
        else:
            out["author_designation"] = "attributed"
    merged = {**current, **out}
    if (
        merged.get("author_designation") in ("original", "attributed", "disputed")
        and not (merged.get("author_name") or "").strip()
    ):
        raise ValidationError(
            "Name the author, or mark the author as unknown.",
            details={"author_name": ["Required for a named attribution."]},
        )
    if merged.get("author_designation") != "tpa" and merged.get("author_name") == TPA_NAME:
        out["author_designation"] = "tpa"
    if (
        merged.get("rights_status") == "public_domain_verified"
        and merged.get("verification_status") != "verified"
    ):
        raise ValidationError(
            "Mark material as public domain only after verifying the attribution and source.",
            details={"rights_status": ["Verify the attribution first."]},
        )
    if merged.get("audio_url") and not (merged.get("audio_transcript") or "").strip():
        raise ValidationError(
            "Add a transcript for the audio.",
            details={"audio_transcript": ["Required with audio."]},
        )
    if merged.get("rights_status") == "restricted" and (
        merged.get("allow_downloads") or merged.get("allow_social")
    ):
        warnings.append("Restricted rights: downloads and social sharing stay off.")
    if merged.get("text") and len(merged["text"]) > 600:
        warnings.append("Long text: check it still reads well on cards and images.")
    return out, warnings


def _terms(ids: Any) -> list[QuoteTerm]:
    if not isinstance(ids, list) or len(ids) > MAX_TERMS:
        raise ValidationError(details={"term_ids": [f"A list of at most {MAX_TERMS} ids."]})
    clean_ids = [i for i in ids if isinstance(i, int) and not isinstance(i, bool)]
    terms = list(db.session.scalars(select(QuoteTerm).where(QuoteTerm.id.in_(clean_ids or [0]))))
    if len(terms) != len(set(clean_ids)) or len(clean_ids) != len(ids):
        raise ValidationError(details={"term_ids": ["Unknown category or theme."]})
    return terms


def _tags(ids: Any) -> list[Tag]:
    if not isinstance(ids, list) or len(ids) > MAX_TAGS:
        raise ValidationError(details={"tag_ids": [f"A list of at most {MAX_TAGS} ids."]})
    clean_ids = [i for i in ids if isinstance(i, int) and not isinstance(i, bool)]
    tags = list(db.session.scalars(select(Tag).where(Tag.id.in_(clean_ids or [0]))))
    if len(tags) != len(set(clean_ids)) or len(clean_ids) != len(ids):
        raise ValidationError(details={"tag_ids": ["Unknown tag."]})
    return tags


# ---- links ---------------------------------------------------------------------------


def links_of(owner_type: str, owner_id: int) -> list[dict[str, Any]]:
    return [
        {"target_type": link.target_type, "target_id": link.target_id, "label": link.label}
        for link in db.session.scalars(
            select(QuoteLink)
            .where(QuoteLink.owner_type == owner_type, QuoteLink.owner_id == owner_id)
            .order_by(QuoteLink.position)
        )
    ]


def _describe_links(links):
    from .links import describe

    return describe(links)


def set_links(owner_type: str, owner_id: int, raw: Any) -> None:
    from .links import target_exists

    if not isinstance(raw, list) or len(raw) > MAX_LINKS:
        raise ValidationError(details={"links": [f"At most {MAX_LINKS} recommendations."]})
    clean_links = []
    seen = set()
    for n, item in enumerate(raw):
        if not isinstance(item, dict) or item.get("target_type") not in LINK_TARGET_TYPES:
            raise ValidationError(details={"links": [f"Recommendation {n + 1}: unknown type."]})
        tid = item.get("target_id")
        if (
            not isinstance(tid, int)
            or isinstance(tid, bool)
            or not target_exists(item["target_type"], tid)
        ):
            raise ValidationError(details={"links": [f"Recommendation {n + 1}: not found."]})
        key = (item["target_type"], tid)
        if key in seen:
            continue
        seen.add(key)
        label = str(item.get("label") or "").strip()[:120]
        if label and plain_text_problem(label):
            raise ValidationError(details={"links": [f"Recommendation {n + 1}: plain text only."]})
        clean_links.append((item["target_type"], tid, label))
    db.session.execute(
        QuoteLink.__table__.delete().where(
            QuoteLink.owner_type == owner_type, QuoteLink.owner_id == owner_id
        )
    )
    for position, (ttype, tid, label) in enumerate(clean_links):
        db.session.add(
            QuoteLink(
                owner_type=owner_type,
                owner_id=owner_id,
                target_type=ttype,
                target_id=tid,
                position=position,
                label=label,
            )
        )


# ---- create / update -----------------------------------------------------------------


def unique_slug(base: str, exclude_id: int | None = None) -> str:
    base = base or "quote"
    slug, n = base, 2
    while db.session.scalar(
        select(Quote.id).where(Quote.slug == slug, Quote.id != (exclude_id or 0))
    ):
        slug = f"{base}-{n}"
        n += 1
    return slug


def _apply(quote: Quote, values: dict[str, Any]) -> set[str]:
    changed = set()
    for field, value in values.items():
        if getattr(quote, field) != value:
            setattr(quote, field, value)
            changed.add(field)
    if "text" in changed:
        quote.fingerprint = qtext.fingerprint(quote.text)
        quote.normalized_text = qtext.normalise(
            " ".join(filter(None, [quote.text, quote.author_name or "", quote.title]))
        )
        quote.simhash = qtext.simhash(quote.text)
    elif changed & {"author_name", "title"}:
        quote.normalized_text = qtext.normalise(
            " ".join(filter(None, [quote.text, quote.author_name or "", quote.title]))
        )
    return changed


def snapshot(quote: Quote) -> dict[str, Any]:
    data = {f: getattr(quote, f) for f in EDIT_FIELDS}
    data.update(
        hashtags=list(quote.hashtags or []),
        term_ids=sorted(t.id for t in quote.terms),
        tag_ids=sorted(t.id for t in quote.tags),
        indexable=quote.indexable,
        status=quote.status,
    )
    return data


def _revision(quote: Quote, actor: User | None, note: str) -> None:
    version = (
        db.session.scalar(
            select(func.max(QuoteRevision.version)).where(QuoteRevision.quote_id == quote.id)
        )
        or 0
    ) + 1
    db.session.add(
        QuoteRevision(
            quote_id=quote.id,
            version=version,
            snapshot=snapshot(quote),
            note=note[:200],
            created_by_id=actor.id if actor else None,
        )
    )


def create(data: dict[str, Any], actor: User, *, note: str = "Created") -> Quote:
    require(actor, "create")
    values, _warnings = clean(data)
    if values.get("indexable"):
        require(actor, "seo", "Only SEO managers can make individual quote pages indexable.")
    quote = Quote(
        public_id=secrets.token_hex(8),
        slug=values.pop("slug", None)
        or unique_slug(qtext.slug_base(values["text"], values.get("title", ""))),
        text="",
        fingerprint="",
        status="draft",
        approval_status="pending",
        created_by_id=actor.id,
        updated_by_id=actor.id,
        content_modified_at=_now(),
    )
    db.session.add(quote)
    _apply(quote, values)
    if "term_ids" in data:
        quote.terms = _terms(data["term_ids"])
    if "tag_ids" in data:
        quote.tags = _tags(data["tag_ids"])
    db.session.flush()
    if "links" in data:
        set_links("quote", quote.id, data["links"])
    _revision(quote, actor, note)
    audit_service.record(
        "quote.created", "quote", quote.id, actor=actor, details={"type": quote.content_type}
    )
    return quote


# Fields that change nothing the public sees (or only narrow it), so they apply at once even
# on a published quote. Everything else proposed by someone without approval rights waits.
DIRECT_FIELDS = {"editorial_notes", "verification_notes", "external_id", "is_featured"}
NARROWING = {"allow_social": False, "allow_downloads": False, "daily_eligible": False}


def _sync_graphics(quote: Quote, actor: User | None, reason: str) -> None:
    from .images.rights import sync_quote

    sync_quote(quote, actor=actor, reason=reason)


def _proposed_state(quote: Quote, values: dict[str, Any]) -> SimpleNamespace:
    state = {f: getattr(quote, f) for f in (*EDIT_FIELDS, "approval_status", "status")}
    state.update(values)
    return SimpleNamespace(**state)


def _withdraw_if_unready(quote: Quote, actor: User | None) -> None:
    """A published or scheduled quote that no longer meets the publishing rules (for
    example, an approver marked its attribution unverified) is taken off the site."""
    if quote.status in ("published", "scheduled") and publish_problems(quote):
        was_public = quote.status == "published"
        quote.status = "draft"
        audit_service.record(
            "quote.withdrawn",
            "quote",
            quote.id,
            actor=actor,
            details={"problems": publish_problems(quote)},
        )
        if was_public:
            record_public_change("quote", quote.id, "quote_withdrawn", actor)


def update(quote: Quote, data: dict[str, Any], actor: User) -> Quote:
    if not can_edit(actor, quote):
        raise ForbiddenError("You can't edit this quote.")
    if "lock_version" in data and data["lock_version"] != quote.lock_version:
        raise ConflictError(
            "Someone else saved this quote since you opened it. Reload to see their changes."
        )
    if quote.status == "archived":
        raise ValidationError("Restore the quote before editing it.")
    values, _warnings = clean({k: v for k, v in data.items() if k != "lock_version"}, quote)
    if "indexable" in values and values["indexable"] != quote.indexable:
        require(actor, "seo", "Only SEO managers can change whether a quote page is indexed.")
    approver = can(actor)["approve"]
    if quote.status in ("published", "scheduled") and not approver:
        return _propose(quote, data, values, actor)
    before_terms = sorted(t.id for t in quote.terms)
    before_tags = sorted(t.id for t in quote.tags)
    changed = _apply(quote, values)
    if "term_ids" in data:
        quote.terms = _terms(data["term_ids"])
        if sorted(t.id for t in quote.terms) != before_terms:
            changed.add("terms")
    if "tag_ids" in data:
        quote.tags = _tags(data["tag_ids"])
        if sorted(t.id for t in quote.tags) != before_tags:
            changed.add("tags")
    if "links" in data:
        set_links("quote", quote.id, data["links"])
        changed.add("links")
    if approver and quote.pending_changes:
        # An approver's save supersedes the proposal (they saw it merged into the form).
        quote.pending_changes = None
        quote.pending_by_id = quote.pending_at = None
        changed.add("proposed changes resolved")
    if not changed:
        return quote
    if changed & REVIEW_FIELDS:
        if not approver and quote.approval_status == "approved":
            quote.approval_status = "pending"
        elif approver and quote.status in ("published", "scheduled"):
            # An approver's own edit to a live quote is its new approval.
            quote.reviewer_id, quote.reviewed_at = actor.id, _now()
    if changed & {"text", "author_name", "attribution", "source_title"}:
        quote.content_modified_at = _now()
    quote.lock_version += 1
    quote.updated_by_id = actor.id
    db.session.flush()
    _revision(quote, actor, "Edited: " + ", ".join(sorted(changed))[:180])
    audit_service.record(
        "quote.updated", "quote", quote.id, actor=actor, details={"fields": sorted(changed)}
    )
    _withdraw_if_unready(quote, actor)
    if quote.status == "published":
        record_public_change("quote", quote.id, "quote_updated", actor)
    _sync_graphics(quote, actor, "edited")
    return quote


def _propose(quote: Quote, data: dict[str, Any], values: dict[str, Any], actor: User) -> Quote:
    """Someone without approval rights edits a published or scheduled quote: the public
    keeps the approved version; the edit is stored as proposed changes for an approver."""
    direct = {k: v for k, v in values.items() if k in DIRECT_FIELDS or k == "indexable"}
    direct.update({k: v for k, v in values.items() if k in NARROWING and v == NARROWING[k]})
    pending = dict(quote.pending_changes or {})
    for field, value in values.items():
        if field in direct:
            pending.pop(field, None)
        elif getattr(quote, field) == value:
            pending.pop(field, None)  # edited back to the live value
        else:
            pending[field] = value
    if "term_ids" in data:
        ids = sorted(t.id for t in _terms(data["term_ids"]))
        if ids == sorted(t.id for t in quote.terms):
            pending.pop("term_ids", None)
        else:
            pending["term_ids"] = ids
    if "tag_ids" in data:
        ids = sorted(t.id for t in _tags(data["tag_ids"]))
        if ids == sorted(t.id for t in quote.tags):
            pending.pop("tag_ids", None)
        else:
            pending["tag_ids"] = ids
    if "links" in data:
        pending["links"] = data["links"]
    changed = _apply(quote, direct)
    before = quote.pending_changes or {}
    if pending != before:
        quote.pending_changes = pending or None
        quote.pending_by_id = actor.id if pending else None
        quote.pending_at = _now() if pending else None
        changed.add("proposed changes")
    if not changed:
        return quote
    quote.lock_version += 1
    quote.updated_by_id = actor.id
    db.session.flush()
    _revision(
        quote, actor, "Proposed: " + ", ".join(sorted(pending))[:180] if pending else "Edited"
    )
    audit_service.record(
        "quote.changes_proposed" if pending else "quote.updated",
        "quote",
        quote.id,
        actor=actor,
        details={"proposed": sorted(pending), "applied": sorted(direct)},
    )
    if direct and quote.status == "published":
        record_public_change("quote", quote.id, "quote_updated", actor)
    if direct:
        _sync_graphics(quote, actor, "edited")
    return quote


def apply_changes(quote: Quote, actor: User, note: str = "") -> Quote:
    """An approver accepts the proposed changes: they become the live version."""
    require(actor, "approve")
    pending = dict(quote.pending_changes or {})
    if not pending:
        raise ValidationError("There are no proposed changes to approve.")
    values, _w = clean(
        {k: v for k, v in pending.items() if k not in ("term_ids", "tag_ids", "links")}, quote
    )
    problems = publish_problems(_proposed_state(quote, values))
    if problems:
        raise ValidationError(
            "The proposed changes can't go live as they are.", details={"quote": problems}
        )
    quote.pending_changes = None
    quote.pending_by_id = quote.pending_at = None
    update(quote, {**pending, "lock_version": quote.lock_version}, actor)
    quote.approval_status = "approved"
    quote.reviewer_id, quote.reviewed_at = actor.id, _now()
    audit_service.record(
        "quote.changes_approved",
        "quote",
        quote.id,
        actor=actor,
        details={"fields": sorted(pending), "note": (note or "")[:200]},
    )
    return quote


def discard_changes(quote: Quote, actor: User) -> Quote:
    if not quote.pending_changes:
        raise ValidationError("There are no proposed changes.")
    if not (can(actor)["approve"] or quote.pending_by_id == actor.id):
        raise ForbiddenError("Only an approver or the person who proposed them can discard them.")
    fields = sorted(quote.pending_changes)
    quote.pending_changes = None
    quote.pending_by_id = quote.pending_at = None
    quote.lock_version += 1
    _revision(quote, actor, "Discarded proposed changes")
    audit_service.record(
        "quote.changes_discarded", "quote", quote.id, actor=actor, details={"fields": fields}
    )
    return quote


# ---- workflow ----------------------------------------------------------------------------


def submit(quote: Quote, actor: User) -> Quote:
    require(actor, "submit")
    if quote.status not in ("draft", "in_review"):
        raise ValidationError("Only drafts can be submitted for review.")
    quote.status = "in_review"
    quote.approval_status = "pending"
    quote.lock_version += 1
    audit_service.record("quote.submitted", "quote", quote.id, actor=actor)
    return quote


def review(quote: Quote, decision: str, note: str, actor: User) -> Quote:
    require(actor, "approve")
    if decision not in ("approved", "changes_requested"):
        raise ValidationError("Choose approve or request changes.")
    if decision == "approved" and is_third_party(quote):
        if quote.verification_status == "unverified":
            raise ValidationError(
                "Review the attribution first: set the verification status "
                "(verified, disputed or not applicable)."
            )
        if quote.rights_status == "not_established":
            raise ValidationError("Record the usage rights before approving a third-party quote.")
    live_before = quote.status in ("published", "scheduled")
    if live_before and quote.pending_changes:
        # The decision is about the proposed changes; the live version stays as approved.
        if decision == "approved":
            return apply_changes(quote, actor, note)
        _note(quote, note, "review of proposed changes")
        quote.lock_version += 1
        audit_service.record(
            "quote.changes_requested", "quote", quote.id, actor=actor, details={"note": note}
        )
        return quote
    quote.approval_status = decision
    quote.reviewer_id = actor.id
    quote.reviewed_at = _now()
    if decision == "changes_requested" and quote.status == "in_review":
        quote.status = "draft"
    if decision == "changes_requested" and live_before:
        # Approval withdrawn from a live quote: it leaves the site at once.
        was_public = quote.status == "published"
        quote.status = "draft"
        audit_service.record("quote.withdrawn", "quote", quote.id, actor=actor)
        if was_public:
            record_public_change("quote", quote.id, "quote_withdrawn", actor)
    note = _note(quote, note, "review")
    quote.lock_version += 1
    _revision(quote, actor, f"Review: {decision}")
    audit_service.record(
        f"quote.{decision}", "quote", quote.id, actor=actor, details={"note": note[:200]}
    )
    _sync_graphics(quote, actor, "review")
    return quote


def _note(quote: Quote, note: str, label: str) -> str:
    note = (note or "").strip()[:500]
    if note:
        stamp = _now().strftime("%Y-%m-%d")
        quote.verification_notes = (
            f"{quote.verification_notes}\n[{stamp} {label}] {note}".strip()
        )[:5000]
    return note


def _parse_when(raw: Any) -> datetime | None:
    if raw in (None, ""):
        return None
    if not isinstance(raw, str):
        raise ValidationError(details={"publish_at": ["Use an ISO date and time."]})
    try:
        when = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValidationError(details={"publish_at": ["Use an ISO date and time."]}) from exc
    if when.tzinfo is None:
        raise ValidationError(details={"publish_at": ["Include the timezone."]})
    return when.astimezone(UTC)


def publish(quote: Quote, body: dict[str, Any], actor: User) -> Quote:
    require(actor, "publish")
    if quote.status == "archived":
        raise ValidationError("Restore the quote before publishing it.")
    problems = publish_problems(quote)
    if problems:
        raise ValidationError("This quote isn't ready to publish.", details={"quote": problems})
    if quote.status == "published":
        raise ValidationError("This quote is already published.")
    when = _parse_when((body or {}).get("publish_at"))
    if when and when > _now():
        quote.status = "scheduled"
        quote.published_at = when
        action = "quote.scheduled"
    else:
        quote.status = "published"
        quote.published_at = _now()
        quote.first_published_at = quote.first_published_at or quote.published_at
        action = "quote.published"
        record_public_change("quote", quote.id, "quote_published", actor)
    quote.lock_version += 1
    audit_service.record(action, "quote", quote.id, actor=actor, details={"at": iso(when)})
    _sync_graphics(quote, actor, "published")
    return quote


def unpublish(quote: Quote, actor: User) -> Quote:
    require(actor, "unpublish")
    if quote.status not in ("published", "scheduled"):
        raise ValidationError("This quote isn't published or scheduled.")
    was_public = quote.status == "published"
    quote.status = "draft"
    quote.lock_version += 1
    audit_service.record("quote.unpublished", "quote", quote.id, actor=actor)
    if was_public:
        record_public_change("quote", quote.id, "quote_unpublished", actor)
    _sync_graphics(quote, actor, "unpublished")
    return quote


def archive(quote: Quote, actor: User) -> Quote:
    require(actor, "archive")
    if quote.status == "archived":
        return quote
    was_public = quote.status == "published"
    quote.status = "archived"
    quote.archived_at = _now()
    quote.lock_version += 1
    audit_service.record("quote.archived", "quote", quote.id, actor=actor)
    if was_public:
        record_public_change("quote", quote.id, "quote_archived", actor)
    _sync_graphics(quote, actor, "archived")
    return quote


def restore(quote: Quote, actor: User) -> Quote:
    require(actor, "archive")
    if quote.status != "archived":
        raise ValidationError("Only archived quotes can be restored.")
    quote.status = "draft"
    quote.archived_at = None
    quote.lock_version += 1
    audit_service.record("quote.restored", "quote", quote.id, actor=actor)
    return quote


def delete_problem(quote: Quote) -> str | None:
    if quote.first_published_at is not None:
        return "It has been published: archive it instead (shared links keep working)."
    if db.session.scalar(
        select(CollectionQuote.id).where(
            CollectionQuote.quote_id == quote.id, CollectionQuote.source == "block"
        )
    ):
        return "A collection uses it: remove it from the collection first."
    if db.session.scalar(select(DailyQuote.id).where(DailyQuote.quote_id == quote.id)):
        return "It is scheduled as daily content: remove it from the schedule first."
    return None


def delete(quote: Quote, actor: User) -> None:
    require(actor, "delete")
    if problem := delete_problem(quote):
        raise ValidationError(f"This quote can't be deleted. {problem}")
    audit_service.record(
        "quote.deleted", "quote", quote.id, actor=actor, details={"text": quote.text[:120]}
    )
    db.session.execute(
        QuoteLink.__table__.delete().where(
            QuoteLink.owner_type == "quote", QuoteLink.owner_id == quote.id
        )
    )
    db.session.delete(quote)
    db.session.flush()


def duplicate(quote: Quote, actor: User) -> Quote:
    data = {f: getattr(quote, f) for f in EDIT_FIELDS if f not in ("slug", "external_id")}
    data["hashtags"] = list(quote.hashtags or [])
    data["term_ids"] = [t.id for t in quote.terms]
    data["tag_ids"] = [t.id for t in quote.tags]
    copy = create(data, actor, note=f"Duplicated from quote {quote.id}")
    copy.verification_status = quote.verification_status
    copy.rights_status = quote.rights_status
    return copy


def publish_due(now: datetime | None = None) -> list[int]:
    """Publish scheduled quotes whose time has passed (called by the publish-due run).
    A quote that is no longer ready stays scheduled and is reported in the audit log."""
    now = now or _now()
    published = []
    for quote in db.session.scalars(
        select(Quote).where(Quote.status == "scheduled", Quote.published_at <= now)
    ):
        problems = publish_problems(quote)
        if problems:
            audit_service.record(
                "quote.schedule_blocked", "quote", quote.id, details={"problems": problems}
            )
            continue
        quote.status = "published"
        quote.first_published_at = quote.first_published_at or quote.published_at
        quote.lock_version += 1
        published.append(quote.id)
        audit_service.record("quote.published", "quote", quote.id, details={"scheduled": True})
        record_public_change("quote", quote.id, "scheduled_published", None)
        _sync_graphics(quote, None, "published")
    return published


# ---- revisions ---------------------------------------------------------------------------


def revisions(quote: Quote) -> list[dict[str, Any]]:
    return [
        {
            "version": r.version,
            "note": r.note,
            "created_at": iso(r.created_at),
            "created_by": r.created_by.display_name if r.created_by else None,
            "snapshot": r.snapshot,
        }
        for r in db.session.scalars(
            select(QuoteRevision)
            .where(QuoteRevision.quote_id == quote.id)
            .order_by(QuoteRevision.version.desc())
            .limit(100)
        )
    ]


def restore_revision(quote: Quote, version: int, actor: User) -> Quote:
    require(actor, "restore")
    rev = db.session.scalar(
        select(QuoteRevision).where(
            QuoteRevision.quote_id == quote.id, QuoteRevision.version == version
        )
    )
    if rev is None:
        raise NotFoundError("Revision not found.")
    data = {
        k: v for k, v in rev.snapshot.items() if k in EDIT_FIELDS or k in ("term_ids", "tag_ids")
    }
    data.pop("slug", None)
    data.pop("external_id", None)
    # Terms or tags deleted since: keep the ones that still exist.
    if "term_ids" in data:
        data["term_ids"] = [i for i in data["term_ids"] if db.session.get(QuoteTerm, i) is not None]
    if "tag_ids" in data:
        data["tag_ids"] = [i for i in data["tag_ids"] if db.session.get(Tag, i) is not None]
    if data.get("image_id") and db.session.get(MediaAsset, data["image_id"]) is None:
        data["image_id"] = None
    return update(quote, data, actor)


# ---- listing ---------------------------------------------------------------------------

SORTS = {
    "updated": (Quote.updated_at.desc(), Quote.id.desc()),
    "created": (Quote.created_at.desc(), Quote.id.desc()),
    "published": (Quote.published_at.desc().nulls_last(), Quote.id.desc()),
    "text": (Quote.normalized_text.asc(), Quote.id.asc()),
    "author": (Quote.author_name.asc().nulls_last(), Quote.id.asc()),
}


def search_condition(q: str):
    """AND of the words, each matched against the normalised text + author + title."""
    words = qtext.normalise(q).split()[:8]
    return [Quote.normalized_text.like(f"%{w}%") for w in words]


def list_quotes(args: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    conditions = []
    if q := (args.get("q") or "").strip():
        conditions += search_condition(q)
    status = args.get("status")
    if status in QUOTE_STATUSES:
        conditions.append(Quote.status == status)
    elif status != "all":
        conditions.append(Quote.status != "archived")
    kind = args.get("kind")
    if kind == "affirmations":
        conditions.append(Quote.content_type.in_(AFFIRMATION_TYPES))
    elif kind == "quotes":
        conditions.append(~Quote.content_type.in_(AFFIRMATION_TYPES))
    if (ctype := args.get("content_type")) in QUOTE_TYPES:
        conditions.append(Quote.content_type == ctype)
    if (v := args.get("verification_status")) in VERIFICATION_STATUSES:
        conditions.append(Quote.verification_status == v)
    if (r := args.get("rights_status")) in RIGHTS_STATUSES:
        conditions.append(Quote.rights_status == r)
    if (a := args.get("approval_status")) in APPROVAL_STATUSES:
        conditions.append(Quote.approval_status == a)
    if author := (args.get("author") or "").strip():
        conditions.append(Quote.author_name == author[:160])
    if str(args.get("featured")) == "true":
        conditions.append(Quote.is_featured.is_(True))
    if str(args.get("daily_eligible")) == "true":
        conditions.append(Quote.daily_eligible.is_(True))
    if str(args.get("has_image")) == "true":
        conditions.append(Quote.image_id.is_not(None))
    if str(args.get("has_image")) == "false":
        conditions.append(Quote.image_id.is_(None))
    term = args.get("term_id")
    if term and str(term).isdigit():
        from ...models.quotes import quote_term_links

        conditions.append(
            Quote.id.in_(
                select(quote_term_links.c.quote_id).where(quote_term_links.c.term_id == int(term))
            )
        )
    if raw_ids := args.get("ids"):
        wanted = [int(i) for i in str(raw_ids).split(",") if i.strip().isdigit()][:100]
        conditions.append(Quote.id.in_(wanted or [0]))
    if (coll := args.get("collection_id")) and str(coll).isdigit():
        conditions.append(
            Quote.id.in_(
                select(CollectionQuote.quote_id).where(CollectionQuote.collection_id == int(coll))
            )
        )
    try:
        page = max(1, int(args.get("page") or 1))
        page_size = min(100, max(1, int(args.get("page_size") or 25)))
    except (TypeError, ValueError):
        page, page_size = 1, 25
    total = db.session.scalar(select(func.count(Quote.id)).where(*conditions)) or 0
    order = SORTS.get(args.get("sort") or "updated", SORTS["updated"])
    rows = db.session.scalars(
        select(Quote)
        .where(*conditions)
        .order_by(*order)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = [summary(q) for q in rows]
    pages = max(1, -(-total // page_size))
    return items, {
        "pagination": {
            "page": page,
            "page_size": page_size,
            "total": total,
            "total_pages": pages,
            "has_next": page < pages,
            "has_prev": page > 1,
        }
    }


# ---- bulk actions ------------------------------------------------------------------------

BULK_MAX = 500


def bulk(action: str, ids: Any, body: dict[str, Any], actor: User) -> dict[str, Any]:
    if not isinstance(ids, list) or not ids or len(ids) > BULK_MAX:
        raise ValidationError(f"Choose between 1 and {BULK_MAX} quotes.")
    results = []
    for qid in ids:
        if not isinstance(qid, int):
            results.append({"id": qid, "ok": False, "error": "Not a quote id."})
            continue
        quote = db.session.get(Quote, qid)
        if quote is None:
            results.append({"id": qid, "ok": False, "error": "Not found."})
            continue
        nested = db.session.begin_nested()
        try:
            if action == "publish":
                publish(quote, body, actor)
            elif action == "unpublish":
                unpublish(quote, actor)
            elif action == "archive":
                archive(quote, actor)
            elif action == "restore":
                restore(quote, actor)
            elif action == "submit":
                submit(quote, actor)
            elif action == "approve":
                review(quote, "approved", str(body.get("note") or ""), actor)
            elif action in ("feature", "unfeature", "daily_on", "daily_off"):
                field = "is_featured" if action in ("feature", "unfeature") else "daily_eligible"
                update(quote, {field: action in ("feature", "daily_on")}, actor)
            elif action == "add_terms":
                extra = _terms(body.get("term_ids") or [])
                update(
                    quote,
                    {"term_ids": sorted({t.id for t in quote.terms} | {t.id for t in extra})},
                    actor,
                )
            elif action == "remove_terms":
                drop = {t.id for t in _terms(body.get("term_ids") or [])}
                update(quote, {"term_ids": [t.id for t in quote.terms if t.id not in drop]}, actor)
            else:
                raise ValidationError("Unknown bulk action.")
            nested.commit()
            results.append({"id": qid, "ok": True, "status": quote.status})
        except (ValidationError, ForbiddenError, ConflictError) as exc:
            nested.rollback()
            message = exc.message
            if isinstance(exc.details, dict) and exc.details.get("quote"):
                message += " " + " ".join(exc.details["quote"])
            results.append({"id": qid, "ok": False, "error": message})
    return {
        "results": results,
        "ok": sum(1 for r in results if r["ok"]),
        "failed": sum(1 for r in results if not r["ok"]),
    }
