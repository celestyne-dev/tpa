"""Social content drafts for quotes (reusing Social Publishing; nothing posts by itself).

A draft holds a caption, hashtags, the chosen platform image and a planned date. It
stays a draft until an administrator with ``social.publish`` *queues* it, which creates a
normal Social Publishing post through ``services.social.posts.create`` (same checks,
duplicate protection, retries, per-platform status and audit). Queueing for a later time
is the manual approval; nothing is ever queued automatically. No new permissions or
platform scopes are requested.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from ...extensions import db
from ...models import CollectionQuote, MediaAsset, Quote, QuoteImage, QuoteSocialDraft, User
from ...utils.errors import NotFoundError, ValidationError
from ...utils.validation import plain_text_problem
from .. import audit_service
from ..serializers import iso
from .library import attribution_line, require, usage_permissions

PLATFORM_SIZES = {"pinterest": ("pinterest", 1000, 1500), "instagram": ("portrait", 1080, 1350)}
_HASHTAG = re.compile(r"^#[A-Za-z0-9_]{1,60}$")


def suggest_hashtags(quote: Quote) -> list[str]:
    tags = ["#thinkpositivealways"]
    for term in quote.terms:
        tag = "#" + re.sub(r"[^a-z0-9]", "", term.name.lower())
        if 2 < len(tag) <= 40:
            tags.append(tag)
    if quote.content_type == "affirmation":
        tags.append("#affirmations")
    else:
        tags.append("#quotes")
    return list(dict.fromkeys(tags + list(quote.hashtags or [])))[:12]


def suggest_caption(quote: Quote) -> str:
    line = f"“{quote.text}”"
    if quote.author_designation != "tpa":
        line += f"\n— {attribution_line(quote)}"
    if quote.reflection:
        line += f"\n\n{quote.reflection[:400]}"
    return line[:2000]


def best_image(quote: Quote, platform: str) -> int | None:
    key, w, h = PLATFORM_SIZES[platform]
    rows = list(
        db.session.scalars(
            select(QuoteImage)
            .where(QuoteImage.quote_id == quote.id)
            .order_by(QuoteImage.created_at.desc())
        )
    )
    for qi in rows:
        if qi.size_key == key or (qi.width, qi.height) == (w, h):
            return qi.media_asset_id
    return rows[0].media_asset_id if rows else quote.image_id


def draft_dict(d: QuoteSocialDraft) -> dict[str, Any]:
    return {
        "id": d.id,
        "quote_id": d.quote_id,
        "quote_text": d.quote.text[:160] if d.quote else "",
        "platform": d.platform,
        "status": d.status,
        "media_asset_id": d.media_asset_id,
        "image": d.media_asset.as_image() if d.media_asset else None,
        "title": d.title,
        "caption": d.caption,
        "hashtags": list(d.hashtags or []),
        "campaign": d.campaign,
        "planned_for": iso(d.planned_for),
        "social_post_id": d.social_post_id,
        "created_at": iso(d.created_at),
    }


def list_drafts(args: dict[str, Any]) -> list[dict[str, Any]]:
    stmt = select(QuoteSocialDraft).order_by(
        QuoteSocialDraft.planned_for.asc().nulls_last(), QuoteSocialDraft.id.desc()
    )
    if (s := args.get("status")) in ("draft", "queued", "discarded"):
        stmt = stmt.where(QuoteSocialDraft.status == s)
    else:
        stmt = stmt.where(QuoteSocialDraft.status != "discarded")
    if (qid := args.get("quote_id")) and str(qid).isdigit():
        stmt = stmt.where(QuoteSocialDraft.quote_id == int(qid))
    if campaign := (args.get("campaign") or "").strip():
        stmt = stmt.where(QuoteSocialDraft.campaign == campaign[:80])
    return [draft_dict(d) for d in db.session.scalars(stmt.limit(200))]


def _clean(data: dict[str, Any], draft: QuoteSocialDraft | None) -> dict[str, Any]:
    errors: dict[str, list[str]] = {}
    out: dict[str, Any] = {}
    if "platform" in data or draft is None:
        if data.get("platform") not in PLATFORM_SIZES:
            errors["platform"] = ["Choose Pinterest or Instagram."]
        out["platform"] = data.get("platform")
    for field, limit in (("title", 100), ("caption", 2200), ("campaign", 80)):
        if field in data:
            value = str(data.get(field) or "").strip()
            if len(value) > limit:
                errors[field] = [f"At most {limit} characters."]
            elif value and (p := plain_text_problem(value)):
                errors[field] = [p]
            out[field] = value
    if "hashtags" in data:
        tags = data["hashtags"] if isinstance(data["hashtags"], list) else []
        bad = [t for t in tags if not isinstance(t, str) or not _HASHTAG.match(t)]
        if bad or len(tags) > 30:
            errors["hashtags"] = ["Up to 30 hashtags like #gratitude."]
        out["hashtags"] = list(dict.fromkeys(tags))
    if "media_asset_id" in data:
        mid = data["media_asset_id"]
        asset = db.session.get(MediaAsset, mid) if isinstance(mid, int) else None
        if mid is not None and (asset is None or asset.visibility != "public"):
            errors["media_asset_id"] = ["Choose a public image."]
        out["media_asset_id"] = mid
    if "planned_for" in data:
        raw = data["planned_for"]
        if raw in (None, ""):
            out["planned_for"] = None
        else:
            try:
                when = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
                if when.tzinfo is None:
                    raise ValueError
                out["planned_for"] = when.astimezone(UTC)
            except ValueError:
                errors["planned_for"] = ["Use an ISO date and time with timezone."]
    if errors:
        raise ValidationError("Some details need attention.", details=errors)
    return out


def create(quote: Quote, data: dict[str, Any], actor: User) -> QuoteSocialDraft:
    require(actor, "edit")
    if quote.status != "published":
        raise ValidationError("Publish the quote before preparing social posts.")
    if not usage_permissions(quote)["social"]:
        raise ValidationError(
            "Social sharing isn't permitted for this quote (rights, review or the "
            "“Eligible for social sharing” switch)."
        )
    values = _clean(data, None)
    platform = values["platform"]
    draft = QuoteSocialDraft(
        quote_id=quote.id,
        platform=platform,
        caption=values.get("caption") or suggest_caption(quote),
        title=values.get("title") or (quote.title or quote.text[:95]),
        hashtags=values.get("hashtags") or suggest_hashtags(quote),
        campaign=values.get("campaign", ""),
        planned_for=values.get("planned_for"),
        media_asset_id=values.get("media_asset_id") or best_image(quote, platform),
        created_by_id=actor.id,
    )
    db.session.add(draft)
    db.session.flush()
    audit_service.record(
        "quote_social_draft.created", "quote", quote.id, actor=actor, details={"platform": platform}
    )
    return draft


def get_draft(draft_id: int) -> QuoteSocialDraft:
    d = db.session.get(QuoteSocialDraft, draft_id)
    if d is None:
        raise NotFoundError("Draft not found.")
    return d


def update(draft: QuoteSocialDraft, data: dict[str, Any], actor: User) -> QuoteSocialDraft:
    require(actor, "edit")
    if draft.status != "draft":
        raise ValidationError("Only drafts can be edited.")
    for field, value in _clean(data, draft).items():
        setattr(draft, field, value)
    return draft


def discard(draft: QuoteSocialDraft, actor: User) -> QuoteSocialDraft:
    require(actor, "edit")
    if draft.status == "queued":
        raise ValidationError("This draft is queued; cancel the post in Social Publishing instead.")
    draft.status = "discarded"
    return draft


def queue(draft: QuoteSocialDraft, data: dict[str, Any], actor: User) -> QuoteSocialDraft:
    """The administrator's explicit approval: create the Social Publishing post."""
    require(actor, "social", "Queueing social posts needs social.publish.")
    if draft.status != "draft":
        raise ValidationError("This draft was already queued or discarded.")
    quote = draft.quote
    if quote is None or quote.status != "published" or not usage_permissions(quote)["social"]:
        raise ValidationError("Social sharing isn't permitted for this quote any more.")
    if not draft.media_asset_id:
        raise ValidationError("Choose an image for the post.")
    from ..social import posts

    caption = draft.caption
    tags = " ".join(draft.hashtags or [])
    if tags and tags not in caption:
        caption = f"{caption}\n\n{tags}"
    payload: dict[str, Any] = {
        "platform": draft.platform,
        "media_asset_id": draft.media_asset_id,
        "text": caption[: 2200 if draft.platform == "instagram" else 800],
        "scheduled_at": data.get("scheduled_at")
        or (
            draft.planned_for.isoformat()
            if draft.planned_for and draft.planned_for > datetime.now(UTC)
            else None
        ),
    }
    if draft.platform == "pinterest":
        payload["title"] = draft.title[:100]
        payload["alt_text"] = (quote.image_alt or quote.text)[:500]
        payload["board_id"] = data.get("board_id")
        collection = db.session.scalar(
            select(CollectionQuote.collection_id)
            .where(CollectionQuote.quote_id == quote.id)
            .limit(1)
        )
        if collection and data.get("link") == "collection":
            payload["article_id"] = collection
        else:
            from ..social.posts import _site

            payload["destination_url"] = f"{_site()}/quotes/q/{quote.slug}"
    post = posts.create(payload, actor)
    post.details = {**(post.details or {}), "quote_id": quote.id, "campaign": draft.campaign}
    draft.status = "queued"
    draft.social_post_id = post.id
    audit_service.record(
        "quote_social_draft.queued",
        "quote",
        quote.id,
        actor=actor,
        details={"social_post_id": post.id},
    )
    return draft
