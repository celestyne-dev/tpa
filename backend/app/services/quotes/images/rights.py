"""Keep generated quote graphics in step with the quote's current rights and status.

A generated graphic (``QuoteImage``) saved to the Media Library is publicly reachable only
while its quote is live on the site *and* its rights and review allow distribution. When
either stops being true (rights revoked, approval withdrawn, attribution disputed, the
quote unpublished or archived), the graphic's files move from public to private storage,
so its direct URL stops working, and the asset is marked private. When the quote qualifies
again, graphics the Studio withheld are moved back.

Shared assets are never touched: if a graphic is also used by unrelated content (an
article, a page, another quote…), it stays public and the quality report lists it for an
editor to decide. Nothing here ever deletes a Media Library asset.
"""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime
from typing import Any

from flask import current_app
from sqlalchemy import select

from ....extensions import db
from ....models import MediaAsset, Quote, QuoteImage, QuoteSocialDraft, User
from ....storage import get_storage
from ... import audit_service


def _now() -> datetime:
    return datetime.now(UTC)


def distributable(quote: Quote | None) -> bool:
    from ..library import is_live
    from .jobs import may_render

    return bool(quote is not None and is_live(quote) and may_render(quote))


def _unrelated_usages(asset: MediaAsset, quote: Quote) -> list[dict[str, Any]]:
    from ...admin.media_admin import usages_for

    own_drafts = set(
        db.session.scalars(select(QuoteSocialDraft.id).where(QuoteSocialDraft.quote_id == quote.id))
    )
    return [
        u
        for u in usages_for(asset)
        if not (u["type"] == "quote" and u["id"] == quote.id)
        and not (u["type"] == "quote_social_draft" and u["id"] in own_drafts)
    ]


def _keys(asset: MediaAsset) -> list[str]:
    return [v.storage_key for v in asset.variants]


def _move(asset: MediaAsset, *, to_public: bool) -> None:
    """Move every variant file of ``asset`` between public and private storage. Copy
    first, then remove the source, so a failure never leaves a file in neither place."""
    storage = get_storage()
    for key in _keys(asset):
        src_public = not to_public
        if storage.exists(key, public=to_public) and not storage.exists(key, public=src_public):
            continue  # already there
        with contextlib.suppress(OSError):
            data = storage.read(key, public=src_public)
            storage.save(key, data, public=to_public)
            storage.delete(key, public=src_public)


def withhold(qi: QuoteImage, reason: str, actor: User | None) -> bool:
    asset = qi.media_asset
    if asset is None or asset.visibility != "public":
        return False
    _move(asset, to_public=False)
    asset.visibility = "private"
    qi.withheld_at, qi.withheld_reason = _now(), reason[:200]
    audit_service.record(
        "quote_image.withheld",
        "media",
        asset.id,
        actor=actor,
        details={"quote_id": qi.quote_id, "reason": reason[:200]},
    )
    return True


def reinstate(qi: QuoteImage, actor: User | None) -> bool:
    asset = qi.media_asset
    if asset is None or qi.withheld_at is None:
        return False
    if asset.visibility == "private":
        _move(asset, to_public=True)
        asset.visibility = "public"
    qi.withheld_at, qi.withheld_reason = None, ""
    audit_service.record(
        "quote_image.reinstated", "media", asset.id, actor=actor, details={"quote_id": qi.quote_id}
    )
    return True


def _reason(quote: Quote) -> str:
    from ..library import is_live

    if quote.status == "archived":
        return "The quote was archived."
    if not is_live(quote):
        return "The quote is not published (or its approval was withdrawn)."
    return "The quote's rights or review no longer allow distribution."


def sync_quote(quote: Quote, *, actor: User | None = None, reason: str = "") -> dict[str, int]:
    """Withhold or reinstate this quote's generated graphics to match its state now."""
    result = {"withheld": 0, "reinstated": 0, "shared_kept": 0}
    graphics = list(db.session.scalars(select(QuoteImage).where(QuoteImage.quote_id == quote.id)))
    if not graphics:
        return result
    ok = distributable(quote)
    for qi in graphics:
        if qi.media_asset is None:
            continue
        if ok:
            result["reinstated"] += reinstate(qi, actor)
        elif qi.media_asset.visibility == "public":
            if _unrelated_usages(qi.media_asset, quote):
                result["shared_kept"] += 1  # used elsewhere: never changed automatically
                continue
            result["withheld"] += withhold(qi, _reason(quote), actor)
    if result["withheld"] or result["reinstated"]:
        from ...publication_service import record_public_change

        record_public_change("quote", quote.id, "quote_graphics_" + (reason or "sync"), actor)
    return result


def shared_public_graphics() -> list[dict[str, Any]]:
    """Graphics left public only because unrelated content uses them (for the quality
    report: an editor decides)."""
    out = []
    for qi in db.session.scalars(select(QuoteImage)):
        if qi.media_asset is None or qi.media_asset.visibility != "public" or qi.quote is None:
            continue
        if not distributable(qi.quote) and _unrelated_usages(qi.media_asset, qi.quote):
            out.append(
                {
                    "quote_id": qi.quote_id,
                    "media_id": qi.media_asset_id,
                    "used_by": [u["label"] for u in _unrelated_usages(qi.media_asset, qi.quote)][
                        :5
                    ],
                }
            )
    return out


def reconcile() -> dict[str, int]:
    """Re-check every quote that has generated graphics (run hourly by the image worker,
    and by ``flask quotes sync-graphics``) so any change path is caught."""
    totals = {"withheld": 0, "reinstated": 0, "shared_kept": 0}
    quote_ids = set(db.session.scalars(select(QuoteImage.quote_id)))
    for quote_id in sorted(quote_ids):
        quote = db.session.get(Quote, quote_id)
        if quote is None:
            continue
        for k, v in sync_quote(quote, reason="reconcile").items():
            totals[k] += v
    db.session.commit()
    if totals["withheld"] or totals["reinstated"]:
        current_app.logger.info("quote graphics reconciled: %s", totals)
    return totals
