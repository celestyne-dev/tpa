"""Editorial quality report, Authors & sources, the Quotes Studio overview, and an
optional source-link check.

Every number comes from the records. The link check is run only when an editor asks for
it, for at most ``LINK_CHECK_MAX`` addresses, with SSRF protection: only http(s) on
ports 80/443, public addresses only (no private, loopback, link-local or reserved
ranges), no redirects followed, short timeouts, nothing stored.
"""

from __future__ import annotations

import ipaddress
import socket
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import func, or_, select

from ...extensions import db
from ...models import ContentImport, DailyQuote, MediaAsset, Quote, QuoteImage, QuoteImageJob
from ...models.quotes import quote_term_links
from ..serializers import iso
from . import text as qtext
from .library import AFFIRMATION_TYPES, attribution_line, safe_url

LINK_CHECK_MAX = 25
SAMPLE = 50


def _rows(stmt, limit=SAMPLE) -> tuple[int, list[dict[str, Any]]]:
    total = db.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = [
        {
            "id": q.id,
            "text": q.text[:160],
            "attribution_line": attribution_line(q),
            "status": q.status,
        }
        for q in db.session.scalars(stmt.order_by(Quote.updated_at.desc()).limit(limit))
    ]
    return total, items


def report() -> dict[str, Any]:
    live = Quote.status != "archived"
    third = Quote.author_designation != "tpa"
    checks: dict[str, dict[str, Any]] = {}

    def add(key, label, stmt, severity="warning"):
        total, items = _rows(stmt)
        checks[key] = {"label": label, "count": total, "items": items, "severity": severity}

    add(
        "missing_attribution",
        "Third-party quotes without a named author",
        select(Quote).where(live, third, or_(Quote.author_name.is_(None), Quote.author_name == "")),
    )
    add(
        "missing_source",
        "Third-party quotes without a source",
        select(Quote).where(live, third, Quote.source_title == "", Quote.source_url.is_(None)),
    )
    add(
        "unverified",
        "Unverified third-party quotations",
        select(Quote).where(live, third, Quote.verification_status == "unverified"),
        "blocking",
    )
    add(
        "missing_rights",
        "Usage rights not established",
        select(Quote).where(live, Quote.rights_status == "not_established"),
        "blocking",
    )
    add(
        "missing_alt",
        "Quote images without alt text",
        select(Quote).where(live, Quote.image_id.is_not(None), Quote.image_alt == ""),
    )
    add(
        "missing_categories",
        "Quotes without a category or theme",
        select(Quote).where(live, ~Quote.id.in_(select(quote_term_links.c.quote_id))),
    )
    add(
        "unpublished",
        "Drafts and scheduled quotes",
        select(Quote).where(Quote.status.in_(("draft", "scheduled"))),
        "info",
    )
    add(
        "awaiting_review",
        "Awaiting editorial review",
        select(Quote).where(
            live, or_(Quote.status == "in_review", Quote.approval_status == "pending")
        ),
        "info",
    )
    add(
        "invalid_source_links",
        "Source links that aren't valid addresses",
        select(Quote).where(live, Quote.source_url.is_not(None), ~Quote.source_url.like("http%")),
    )
    # Exact duplicates: groups of the same normalised text.
    groups = db.session.execute(
        select(Quote.fingerprint, func.count())
        .where(live)
        .group_by(Quote.fingerprint)
        .having(func.count() > 1)
        .limit(SAMPLE)
    ).all()
    dup_items = []
    for fp, n in groups:
        qs = list(db.session.scalars(select(Quote).where(Quote.fingerprint == fp, live).limit(5)))
        dup_items.append(
            {
                "count": n,
                "quotes": [
                    {
                        "id": q.id,
                        "text": q.text[:160],
                        "attribution_line": attribution_line(q),
                        "status": q.status,
                    }
                    for q in qs
                ],
            }
        )
    checks["duplicates"] = {
        "label": "Duplicate quotes (same words, ignoring case, punctuation and quotation marks)",
        "count": len(groups),
        "groups": dup_items,
        "severity": "warning",
    }
    checks["near_duplicates"] = near_duplicate_pairs()
    # Images: the same file used for different quotes (by content checksum).
    img_groups = db.session.execute(
        select(MediaAsset.checksum, func.count(func.distinct(QuoteImage.quote_id)))
        .join(QuoteImage, QuoteImage.media_asset_id == MediaAsset.id)
        .where(MediaAsset.checksum.is_not(None))
        .group_by(MediaAsset.checksum)
        .having(func.count(func.distinct(QuoteImage.quote_id)) > 1)
        .limit(SAMPLE)
    ).all()
    checks["duplicate_images"] = {
        "label": "The same image file attached to different quotes",
        "count": len(img_groups),
        "severity": "warning",
    }
    from .images.rights import shared_public_graphics

    shared = shared_public_graphics()
    checks["shared_graphics"] = {
        "label": "Graphics still public only because other content uses them (the quote no "
        "longer allows distribution: replace the image in that content, then it can be "
        "withheld)",
        "count": len(shared),
        "items": shared[:SAMPLE],
        "severity": "error",
    }
    pending = list(
        db.session.scalars(
            select(Quote).where(Quote.pending_changes.is_not(None)).order_by(Quote.pending_at)
        )
    )
    checks["pending_changes"] = {
        "label": "Live quotes with proposed changes waiting for approval",
        "count": len(pending),
        "items": [{"id": q.id, "text": q.text[:160], "status": q.status} for q in pending[:SAMPLE]],
        "severity": "warning",
    }
    return {
        "checks": checks,
        "generated_at": iso(datetime.now(UTC)),
        "total_quotes": db.session.scalar(select(func.count(Quote.id)).where(live)) or 0,
    }


def near_duplicate_pairs(limit: int = 30, window: int = 2000) -> dict[str, Any]:
    """Potential near-duplicates among the most recently changed ``window`` quotes
    (warnings for review; nothing is merged). Each quote's own editor page checks it
    against the whole library."""
    rows = db.session.execute(
        select(Quote.id, Quote.simhash, Quote.fingerprint)
        .where(Quote.status != "archived")
        .order_by(Quote.updated_at.desc())
        .limit(window)
    ).all()
    pairs: list[tuple[int, int, int]] = []
    for i, (a, ha, fa) in enumerate(rows):
        for b, hb, fb in rows[i + 1 :]:
            if fa != fb and qtext.distance(ha, hb) <= qtext.NEAR_DISTANCE:
                pairs.append((qtext.distance(ha, hb), min(a, b), max(a, b)))
    pairs.sort()
    out = []
    for _d, a, b in pairs[:limit]:
        qa, qb = db.session.get(Quote, a), db.session.get(Quote, b)
        out.append(
            {
                "quotes": [
                    {
                        "id": q.id,
                        "text": q.text[:160],
                        "attribution_line": attribution_line(q),
                        "status": q.status,
                    }
                    for q in (qa, qb)
                ]
            }
        )
    return {
        "label": "Potential near-duplicates (review; never merged automatically)",
        "count": len(pairs),
        "pairs": out,
        "severity": "info",
        "scope": f"the {window} most recently changed quotes",
    }


def authors() -> list[dict[str, Any]]:
    """Authors and sources: counts per author, verification, spelling variants."""
    rows = db.session.execute(
        select(
            Quote.author_name,
            Quote.author_designation,
            Quote.verification_status,
            func.count(),
        )
        .where(Quote.status != "archived", Quote.author_name.is_not(None))
        .group_by(Quote.author_name, Quote.author_designation, Quote.verification_status)
    ).all()
    grouped: dict[str, dict[str, Any]] = {}
    for name, designation, verification, n in rows:
        key = qtext.normalise(name)
        g = grouped.setdefault(
            key,
            {
                "name": name,
                "variants": set(),
                "total": 0,
                "verified": 0,
                "unverified": 0,
                "designations": set(),
            },
        )
        g["variants"].add(name)
        g["total"] += n
        g["designations"].add(designation)
        if verification == "verified":
            g["verified"] += n
        elif verification == "unverified":
            g["unverified"] += n
    sources = dict(
        db.session.execute(
            select(Quote.author_name, func.count(func.distinct(Quote.source_title)))
            .where(Quote.source_title != "")
            .group_by(Quote.author_name)
        ).all()
    )
    out = []
    for g in grouped.values():
        variants = sorted(g["variants"])
        out.append(
            {
                "name": g["name"],
                "variants": variants,
                "inconsistent_spelling": len(variants) > 1,
                "total": g["total"],
                "verified": g["verified"],
                "unverified": g["unverified"],
                "designations": sorted(g["designations"]),
                "sources": sum(sources.get(v, 0) for v in variants),
            }
        )
    return sorted(out, key=lambda r: (-r["total"], r["name"]))


def overview() -> dict[str, Any]:
    def count(*conds):
        return db.session.scalar(select(func.count(Quote.id)).where(*conds)) or 0

    aff = Quote.content_type.in_(AFFIRMATION_TYPES)
    from .daily import today

    start = today()
    upcoming = [
        {
            "kind": d.kind,
            "day": d.day.isoformat(),
            "text": d.quote.text[:120],
            "status": d.quote.status,
        }
        for d in db.session.scalars(
            select(DailyQuote)
            .where(DailyQuote.day >= start, DailyQuote.day <= start + timedelta(days=14))
            .order_by(DailyQuote.day, DailyQuote.kind)
        )
    ]
    imports = [
        {
            "id": j.id,
            "kind": j.kind,
            "status": j.status,
            "source_name": j.source_name,
            "created_at": iso(j.created_at),
        }
        for j in db.session.scalars(
            select(ContentImport)
            .where(ContentImport.kind.in_(("quotes", "quote_library", "daily_schedule")))
            .order_by(ContentImport.created_at.desc())
            .limit(5)
        )
    ]
    jobs = [
        {
            "id": j.id,
            "status": j.status,
            "template": j.template_name,
            "total": j.total,
            "done": j.done,
            "failed": j.failed,
            "created_at": iso(j.created_at),
        }
        for j in db.session.scalars(
            select(QuoteImageJob).order_by(QuoteImageJob.created_at.desc()).limit(5)
        )
    ]
    dup_groups = db.session.scalar(
        select(func.count()).select_from(
            select(Quote.fingerprint)
            .where(Quote.status != "archived")
            .group_by(Quote.fingerprint)
            .having(func.count() > 1)
            .subquery()
        )
    )
    return {
        "counts": {
            "total": count(Quote.status != "archived"),
            "published": count(Quote.status == "published", ~aff),
            "drafts": count(Quote.status.in_(("draft", "in_review"))),
            "scheduled": count(Quote.status == "scheduled"),
            "archived": count(Quote.status == "archived"),
            "affirmations_published": count(Quote.status == "published", aff),
            "awaiting_attribution_review": count(
                Quote.status != "archived",
                Quote.author_designation != "tpa",
                Quote.verification_status == "unverified",
            ),
            "awaiting_approval": count(
                Quote.status != "archived", Quote.approval_status == "pending"
            ),
            "duplicate_groups": dup_groups or 0,
            "daily_eligible": count(Quote.status == "published", Quote.daily_eligible.is_(True)),
        },
        "upcoming_daily": upcoming,
        "imports": imports,
        "image_jobs": jobs,
    }


# ---- link check --------------------------------------------------------------------------


def _public_host(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global or ip.is_multicast:
            return False
    return True


def check_links(quote_ids: list[int] | None = None) -> list[dict[str, Any]]:
    import urllib.request

    stmt = select(Quote).where(Quote.source_url.is_not(None), Quote.source_url.like("http%"))
    if quote_ids:
        stmt = stmt.where(Quote.id.in_(quote_ids[:LINK_CHECK_MAX]))
    results = []

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):  # noqa: ANN002
            return None

    opener = urllib.request.build_opener(NoRedirect)
    for quote in db.session.scalars(stmt.order_by(Quote.updated_at.desc()).limit(LINK_CHECK_MAX)):
        url = quote.source_url
        result = {"id": quote.id, "url": url}
        parsed = urlparse(url)
        if safe_url(url) or parsed.port not in (None, 80, 443) or not parsed.hostname:
            results.append({**result, "ok": False, "status": "invalid address"})
            continue
        if not _public_host(parsed.hostname):
            results.append({**result, "ok": False, "status": "not a public address"})
            continue
        try:
            req = urllib.request.Request(
                url, method="HEAD", headers={"User-Agent": "TPA link check"}
            )
            with opener.open(req, timeout=5) as resp:  # noqa: S310 - checked above
                code = resp.status
            results.append({**result, "ok": code < 400, "status": str(code)})
        except urllib.error.HTTPError as exc:
            ok = exc.code in (301, 302, 303, 307, 308, 405)  # redirects / HEAD not allowed
            results.append({**result, "ok": ok, "status": str(exc.code)})
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            results.append({**result, "ok": False, "status": type(exc).__name__})
    return results
