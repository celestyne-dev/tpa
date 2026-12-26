"""Quote interaction counters and the Quotes Studio analytics report.

``POST /api/v1/analytics/quote-event`` adds 1 to a per-day counter
(day, event, quote, collection). Nothing else is stored: no visitor hash, IP address,
user agent, account, session or search text. The same rules as page-view analytics apply
(tracking switch, bots, Do Not Track / Global Privacy Control, cross-site requests,
consent mode). A "share" is a click on a share button, never a confirmed share.

Collection views come from the existing page-view analytics (``/quotes/<slug>`` paths);
the report reads them, it doesn't count them again.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from typing import Any

from flask import current_app
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from ...extensions import db
from ...models import (
    AnalyticsDailyPage,
    AnalyticsPageView,
    Article,
    ContentImport,
    Quote,
    QuoteEventDaily,
    QuoteImageJob,
    QuoteSave,
    QuoteTerm,
)
from ...models.quotes import QUOTE_EVENTS, quote_term_links
from .library import attribution_line, live_condition

MAX_BODY = 512


def record(event: str, quote_id: int = 0, collection_id: int = 0, day: date | None = None) -> None:
    if event not in QUOTE_EVENTS:
        return
    day = day or datetime.now(UTC).date()
    key = dict(day=day, event=event, quote_id=quote_id or 0, collection_id=collection_id or 0)
    result = db.session.execute(
        update(QuoteEventDaily)
        .where(*(getattr(QuoteEventDaily, k) == v for k, v in key.items()))
        .values(count=QuoteEventDaily.count + 1)
    )
    if result.rowcount:
        return
    try:
        with db.session.begin_nested():
            db.session.add(QuoteEventDaily(**key, count=1))
    except IntegrityError:  # created concurrently
        db.session.execute(
            update(QuoteEventDaily)
            .where(*(getattr(QuoteEventDaily, k) == v for k, v in key.items()))
            .values(count=QuoteEventDaily.count + 1)
        )


def collect(raw: bytes) -> dict[str, Any]:
    """Count one interaction if it qualifies (never raises for bad input)."""
    from ..analytics import tracking

    if not tracking.enabled():
        return {"recorded": False, "reason": "disabled"}
    if len(raw) > MAX_BODY:
        return {"recorded": False, "reason": "too_large"}
    if problem := tracking._request_problem():  # noqa: SLF001 - shared request rules
        return {"recorded": False, "reason": problem}
    try:
        data = json.loads(raw.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return {"recorded": False, "reason": "malformed"}
    if not isinstance(data, dict):
        return {"recorded": False, "reason": "malformed"}
    if (
        current_app.config.get("PRIVACY_STATISTICS_MODE") == "consent"
        and data.get("consent") is not True
    ):
        return {"recorded": False, "reason": "no_consent"}
    event = data.get("event")
    if event not in QUOTE_EVENTS or event == "save":  # saves are counted server-side
        return {"recorded": False, "reason": "event"}
    quote_id = collection_id = 0
    ref = data.get("quote")
    if isinstance(ref, str) and 0 < len(ref) <= 160:
        quote_id = (
            db.session.scalar(
                select(Quote.id).where(
                    (Quote.public_id == ref) | (Quote.slug == ref), live_condition()
                )
            )
            or 0
        )
    coll = data.get("collection")
    if isinstance(coll, str) and 0 < len(coll) <= 200:
        collection_id = (
            db.session.scalar(
                select(Article.id).where(
                    Article.slug == coll,
                    Article.content_type == "quotes",
                    Article.status == "published",
                )
            )
            or 0
        )
    if not quote_id and not collection_id and event not in ("daily_view",):
        return {"recorded": False, "reason": "unknown_content"}
    record(event, quote_id, collection_id)
    return {"recorded": True}


def prune(days: int | None = None) -> int:
    """Delete counters older than the aggregate retention (same as page analytics)."""
    keep = days or current_app.config.get("ANALYTICS_AGGREGATE_RETENTION_DAYS", 730)
    cutoff = datetime.now(UTC).date() - timedelta(days=keep)
    result = db.session.execute(
        QuoteEventDaily.__table__.delete().where(QuoteEventDaily.day < cutoff)
    )
    return result.rowcount or 0


# ---- report ----------------------------------------------------------------------------------


def report(days: int = 30) -> dict[str, Any]:
    days = max(1, min(days, 365))
    since = datetime.now(UTC).date() - timedelta(days=days - 1)
    totals = dict(
        db.session.execute(
            select(QuoteEventDaily.event, func.sum(QuoteEventDaily.count))
            .where(QuoteEventDaily.day >= since)
            .group_by(QuoteEventDaily.event)
        ).all()
    )
    by_day = [
        {"day": d.isoformat(), "event": e, "count": int(c)}
        for d, e, c in db.session.execute(
            select(QuoteEventDaily.day, QuoteEventDaily.event, func.sum(QuoteEventDaily.count))
            .where(QuoteEventDaily.day >= since)
            .group_by(QuoteEventDaily.day, QuoteEventDaily.event)
            .order_by(QuoteEventDaily.day)
        )
    ]
    top = db.session.execute(
        select(QuoteEventDaily.quote_id, func.sum(QuoteEventDaily.count).label("n"))
        .where(QuoteEventDaily.day >= since, QuoteEventDaily.quote_id > 0)
        .group_by(QuoteEventDaily.quote_id)
        .order_by(func.sum(QuoteEventDaily.count).desc())
        .limit(15)
    ).all()
    top_quotes = []
    for qid, n in top:
        q = db.session.get(Quote, qid)
        if q is not None:
            per = dict(
                db.session.execute(
                    select(QuoteEventDaily.event, func.sum(QuoteEventDaily.count))
                    .where(QuoteEventDaily.day >= since, QuoteEventDaily.quote_id == qid)
                    .group_by(QuoteEventDaily.event)
                ).all()
            )
            top_quotes.append(
                {
                    "id": q.id,
                    "text": q.text[:160],
                    "attribution_line": attribution_line(q),
                    "total": int(n),
                    "events": {k: int(v) for k, v in per.items()},
                }
            )
    # Collection page views (existing privacy-friendly page analytics).
    views = db.session.execute(
        select(AnalyticsDailyPage.path, func.sum(AnalyticsDailyPage.views))
        .where(AnalyticsDailyPage.day >= since, AnalyticsDailyPage.path.like("/quotes/%"))
        .group_by(AnalyticsDailyPage.path)
        .order_by(func.sum(AnalyticsDailyPage.views).desc())
        .limit(20)
    ).all()
    today_views = db.session.execute(
        select(AnalyticsPageView.path, func.count())
        .where(
            AnalyticsPageView.day >= max(since, datetime.now(UTC).date()),
            AnalyticsPageView.path.like("/quotes%"),
        )
        .group_by(AnalyticsPageView.path)
    ).all()
    merged: dict[str, int] = {p: int(v or 0) for p, v in views}
    for p, v in today_views:
        merged[p] = merged.get(p, 0) + int(v)
    collection_views = sorted(
        [
            {"path": p, "views": v}
            for p, v in merged.items()
            if p.count("/") == 2 and not p.startswith("/quotes/page")
        ],
        key=lambda r: -r["views"],
    )[:15]
    landing_views = sum(v for p, v in merged.items() if p == "/quotes")
    # Popular categories: interactions with quotes in each category.
    cat_rows = db.session.execute(
        select(QuoteTerm.name, QuoteTerm.kind, func.sum(QuoteEventDaily.count))
        .join(quote_term_links, quote_term_links.c.term_id == QuoteTerm.id)
        .join(QuoteEventDaily, QuoteEventDaily.quote_id == quote_term_links.c.quote_id)
        .where(QuoteEventDaily.day >= since)
        .group_by(QuoteTerm.name, QuoteTerm.kind)
        .order_by(func.sum(QuoteEventDaily.count).desc())
        .limit(12)
    ).all()
    affirmation_events = db.session.scalar(
        select(func.sum(QuoteEventDaily.count))
        .join(Quote, Quote.id == QuoteEventDaily.quote_id)
        .where(QuoteEventDaily.day >= since, Quote.content_type == "affirmation")
    )
    imports = db.session.execute(
        select(ContentImport.kind, ContentImport.status, func.count())
        .where(
            ContentImport.kind.in_(("quotes", "quote_library", "daily_schedule")),
            ContentImport.created_at >= datetime.combine(since, datetime.min.time(), tzinfo=UTC),
        )
        .group_by(ContentImport.kind, ContentImport.status)
    ).all()
    jobs = db.session.execute(
        select(
            func.count(),
            func.coalesce(func.sum(QuoteImageJob.done), 0),
            func.coalesce(func.sum(QuoteImageJob.failed), 0),
        ).where(
            QuoteImageJob.created_at >= datetime.combine(since, datetime.min.time(), tzinfo=UTC)
        )
    ).one()
    return {
        "days": days,
        "since": since.isoformat(),
        "totals": {e: int(totals.get(e, 0)) for e in QUOTE_EVENTS},
        "by_day": by_day,
        "top_quotes": top_quotes,
        "collection_views": collection_views,
        "landing_views": landing_views,
        "categories": [{"name": n, "kind": k, "interactions": int(c)} for n, k, c in cat_rows],
        "affirmation_interactions": int(affirmation_events or 0),
        "saved_quotes_total": db.session.scalar(select(func.count(QuoteSave.id))) or 0,
        "imports": [{"kind": k, "status": s, "count": c} for k, s, c in imports],
        "image_generation": {"jobs": jobs[0], "images": int(jobs[1]), "failed": int(jobs[2])},
        "notes": [
            "Share counts are clicks on share buttons, not confirmed shares.",
            "Counts are anonymous daily totals; no individual visitor is tracked.",
            "Collection views come from the site's page-view analytics.",
        ],
    }
