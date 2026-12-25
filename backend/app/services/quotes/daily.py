"""Quote of the Day and Affirmation of the Day.

**When a day starts.** Daily content is keyed by calendar date in one publication
timezone (Quotes Studio › Daily settings; default ``Africa/Nairobi``, UTC+3, no daylight
saving). The item for 1 March 2027 is shown from 00:00 to 23:59 in that timezone, i.e.
from 21:00 UTC on 28 February: the same item for every visitor worldwide at the same
moment, whatever their own clock says.

**Refreshing pages.** The existing publish-due run (worker / timer) checks once per run
whether the local date has changed and, if so, queues one normal site rebuild, so the
prerendered pages switch within minutes of midnight. The browser also asks the API for
today's items, so a page served from cache corrects itself on load. No new scheduler.

**Fallback.** With nothing scheduled (or the scheduled quote not published), the day
shows — depending on the setting — nothing, or the next quote in a stable rotation over
published quotes marked "eligible for Quote of the Day". The rotation never picks a quote
scheduled (or shown by rotation) within the repeat window, so there is no unintended
recent repetition; with a small pool it repeats only after every eligible quote was used.
"""

from __future__ import annotations

import zoneinfo
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select

from ...extensions import db
from ...models import DailyQuote, Quote, SiteSetting, User
from ...models.quotes import DAILY_KINDS
from ...utils.errors import NotFoundError, ValidationError
from .. import audit_service
from ..publication_service import record_public_change
from ..serializers import iso
from .library import AFFIRMATION_TYPES, require

SETTINGS_KEY = "quotes.daily"
RENDERED_KEY = "quotes.daily_rendered_day"
DEFAULTS = {"timezone": "Africa/Nairobi", "fallback": "rotate", "repeat_days": 60}
MAX_RANGE_DAYS = 400


def _now() -> datetime:
    return datetime.now(UTC)


def settings() -> dict[str, Any]:
    row = db.session.get(SiteSetting, SETTINGS_KEY)
    value = row.value if row is not None and isinstance(row.value, dict) else {}
    return {**DEFAULTS, **{k: v for k, v in value.items() if k in DEFAULTS}}


def update_settings(data: dict[str, Any], actor: User) -> dict[str, Any]:
    require(actor, "publish", "Changing daily content settings needs articles.publish.")
    if not isinstance(data, dict):
        raise ValidationError("Send a JSON object.")
    current = settings()
    errors: dict[str, list[str]] = {}
    if "timezone" in data:
        try:
            zoneinfo.ZoneInfo(str(data["timezone"]))
            current["timezone"] = str(data["timezone"])
        except (zoneinfo.ZoneInfoNotFoundError, ValueError):
            errors["timezone"] = ["Use an IANA timezone such as Africa/Nairobi or UTC."]
    if "fallback" in data:
        if data["fallback"] not in ("rotate", "none"):
            errors["fallback"] = ["Choose rotate or none."]
        current["fallback"] = data["fallback"]
    if "repeat_days" in data:
        if not isinstance(data["repeat_days"], int) or not 0 <= data["repeat_days"] <= 365:
            errors["repeat_days"] = ["A number of days from 0 to 365."]
        current["repeat_days"] = data["repeat_days"]
    if errors:
        raise ValidationError("Some settings need attention.", details=errors)
    row = db.session.get(SiteSetting, SETTINGS_KEY)
    if row is None:
        row = SiteSetting(key=SETTINGS_KEY)
        db.session.add(row)
    row.value = current
    row.updated_by_id = actor.id
    audit_service.record(
        "daily_quote.settings", "site_setting", SETTINGS_KEY, actor=actor, details=current
    )
    record_public_change("daily_quote", None, "daily_settings_changed", actor)
    return current


def tz() -> zoneinfo.ZoneInfo:
    try:
        return zoneinfo.ZoneInfo(settings()["timezone"])
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        return zoneinfo.ZoneInfo("UTC")


def today(now: datetime | None = None) -> date:
    return (now or _now()).astimezone(tz()).date()


def day_window(day: date) -> tuple[datetime, datetime]:
    """The UTC interval during which ``day`` is the current day."""
    zone = tz()
    start = datetime(day.year, day.month, day.day, tzinfo=zone)
    end = start + timedelta(days=1)
    return start.astimezone(UTC), end.astimezone(UTC)


def _kind_filter(kind: str):
    if kind == "affirmation":
        return Quote.content_type.in_(AFFIRMATION_TYPES)
    return ~Quote.content_type.in_(AFFIRMATION_TYPES)


def eligible(kind: str) -> list[int]:
    return list(
        db.session.scalars(
            select(Quote.id)
            .where(Quote.status == "published", Quote.daily_eligible.is_(True), _kind_filter(kind))
            .order_by(Quote.id)
        )
    )


def _scheduled_between(kind: str, start: date, end: date) -> dict[date, DailyQuote]:
    return {
        d.day: d
        for d in db.session.scalars(
            select(DailyQuote).where(
                DailyQuote.kind == kind, DailyQuote.day >= start, DailyQuote.day <= end
            )
        )
    }


def rotation_pick(
    kind: str, day: date, *, pool: list[int] | None = None, recent: set[int] | None = None
) -> int | None:
    """The fallback quote for ``day``: a stable rotation, skipping quotes scheduled within
    the repeat window around that day."""
    pool = eligible(kind) if pool is None else pool
    if not pool:
        return None
    window = settings()["repeat_days"]
    if recent is None:
        around = _scheduled_between(
            kind, day - timedelta(days=window), day + timedelta(days=window)
        )
        recent = {d.quote_id for d in around.values()}
    candidates = [q for q in pool if q not in recent] or pool
    return candidates[day.toordinal() % len(candidates)]


def resolve(kind: str, day: date) -> tuple[Quote | None, str]:
    """(quote, "scheduled" | "fallback" | "none") actually shown on ``day``."""
    entry = db.session.scalar(
        select(DailyQuote).where(DailyQuote.kind == kind, DailyQuote.day == day)
    )
    if entry is not None and entry.quote.status == "published":
        return entry.quote, "scheduled"
    if settings()["fallback"] != "rotate":
        return None, "none"
    qid = rotation_pick(kind, day)
    return (db.session.get(Quote, qid), "fallback") if qid else (None, "none")


def public_today(now: datetime | None = None) -> dict[str, Any]:
    from .public import card

    day = today(now)
    out: dict[str, Any] = {"date": day.isoformat(), "timezone": settings()["timezone"]}
    start, end = day_window(day)
    out["starts_at"], out["ends_at"] = iso(start), iso(end)
    for kind in DAILY_KINDS:
        quote, _source = resolve(kind, day)
        out[kind] = card(quote) if quote else None
    return out


def boundary_passed(now: datetime | None = None) -> bool:
    """True once per new local day (recorded, so overlapping runs rebuild only once)."""
    day = today(now).isoformat()
    row = db.session.get(SiteSetting, RENDERED_KEY)
    if row is not None and row.value == day:
        return False
    if row is None:
        # First run after installation: record the day without a rebuild.
        db.session.add(SiteSetting(key=RENDERED_KEY, value=day))
        db.session.flush()
        return False
    row.value = day
    db.session.flush()
    # Nothing daily to show (no schedule, no eligible pool): no rebuild needed.
    has_content = db.session.scalar(select(DailyQuote.id).limit(1)) is not None or any(
        eligible(kind) for kind in DAILY_KINDS
    )
    return bool(has_content)


# ---- admin -------------------------------------------------------------------------------


def _parse_day(raw: Any, field: str = "day") -> date:
    try:
        return date.fromisoformat(str(raw))
    except ValueError as exc:
        raise ValidationError(details={field: ["Use a date as YYYY-MM-DD."]}) from exc


def calendar(kind: str, start: date, end: date) -> dict[str, Any]:
    from .library import attribution_line

    if kind not in DAILY_KINDS:
        raise ValidationError("Unknown kind.")
    if (end - start).days > MAX_RANGE_DAYS or end < start:
        raise ValidationError(f"Choose a range of at most {MAX_RANGE_DAYS} days.")
    scheduled = _scheduled_between(kind, start, end)
    cfg = settings()
    pool = eligible(kind)
    window = cfg["repeat_days"]
    around = _scheduled_between(kind, start - timedelta(days=window), end + timedelta(days=window))
    days = []
    current = today()
    d = start
    while d <= end:
        entry = scheduled.get(d)
        row: dict[str, Any] = {
            "day": d.isoformat(),
            "is_today": d == current,
            "is_past": d < current,
        }
        if entry is not None:
            q = entry.quote
            row.update(
                source="scheduled",
                quote={
                    "id": q.id,
                    "text": q.text[:240],
                    "attribution_line": attribution_line(q),
                    "status": q.status,
                },
                note=entry.note,
                warning=None
                if q.status == "published"
                else "Not published: the fallback is shown instead.",
            )
        elif cfg["fallback"] == "rotate" and pool:
            recent = {e.quote_id for day, e in around.items() if abs((day - d).days) <= window}
            qid = rotation_pick(kind, d, pool=pool, recent=recent)
            q = db.session.get(Quote, qid)
            row.update(
                source="fallback",
                quote={
                    "id": q.id,
                    "text": q.text[:240],
                    "attribution_line": attribution_line(q),
                    "status": q.status,
                },
            )
        else:
            row.update(source="none", quote=None)
        days.append(row)
        d += timedelta(days=1)
    return {
        "kind": kind,
        "from": start.isoformat(),
        "to": end.isoformat(),
        "today": current.isoformat(),
        "settings": cfg,
        "eligible": len(pool),
        "days": days,
    }


def _repeat_conflict(
    kind: str, day: date, quote_id: int, ignore_day: date | None = None
) -> date | None:
    window = settings()["repeat_days"]
    if not window:
        return None
    rows = db.session.scalars(
        select(DailyQuote.day).where(
            DailyQuote.kind == kind,
            DailyQuote.quote_id == quote_id,
            DailyQuote.day >= day - timedelta(days=window),
            DailyQuote.day <= day + timedelta(days=window),
            DailyQuote.day != day,
        )
    )
    for other in rows:
        if other != ignore_day:
            return other
    return None


def check_quote(kind: str, quote: Quote) -> None:
    if quote.status == "archived":
        raise ValidationError("Archived quotes can't be scheduled.")
    is_aff = quote.content_type in AFFIRMATION_TYPES
    if kind == "affirmation" and not is_aff:
        raise ValidationError("Affirmation of the Day needs an affirmation.")
    if kind == "quote" and is_aff:
        raise ValidationError("Schedule affirmations as Affirmation of the Day.")


def schedule(
    kind: str,
    raw_day: Any,
    quote_id: Any,
    actor: User,
    *,
    note: str = "",
    replace: bool = False,
    allow_repeat: bool = False,
) -> DailyQuote:
    require(actor, "publish", "Scheduling daily content needs articles.publish.")
    if kind not in DAILY_KINDS:
        raise ValidationError("Unknown kind.")
    day = _parse_day(raw_day)
    quote = db.session.get(Quote, quote_id) if isinstance(quote_id, int) else None
    if quote is None:
        raise NotFoundError("Quote not found.")
    check_quote(kind, quote)
    if not allow_repeat and (other := _repeat_conflict(kind, day, quote.id)):
        raise ValidationError(
            f"This quote is already scheduled on {other.isoformat()} (within "
            f"{settings()['repeat_days']} days). Confirm to repeat it.",
            details={"allow_repeat": ["Repeated within the window."]},
        )
    entry = db.session.scalar(
        select(DailyQuote).where(DailyQuote.kind == kind, DailyQuote.day == day)
    )
    if entry is not None and not replace and entry.quote_id != quote.id:
        raise ValidationError(
            f"{day.isoformat()} already has a scheduled item. Confirm to replace it.",
            details={"replace": ["Already scheduled."]},
        )
    if entry is None:
        entry = DailyQuote(kind=kind, day=day, quote_id=quote.id, created_by_id=actor.id)
        db.session.add(entry)
    else:
        entry.quote_id = quote.id
    entry.note = (note or "").strip()[:300]
    db.session.flush()
    audit_service.record(
        "daily_quote.scheduled",
        "daily_quote",
        entry.id,
        actor=actor,
        details={"kind": kind, "day": day.isoformat(), "quote_id": quote.id},
    )
    if day == today():
        record_public_change("daily_quote", entry.id, "daily_quote_changed", actor)
    return entry


def unschedule(kind: str, raw_day: Any, actor: User) -> None:
    require(actor, "publish", "Scheduling daily content needs articles.publish.")
    day = _parse_day(raw_day)
    entry = db.session.scalar(
        select(DailyQuote).where(DailyQuote.kind == kind, DailyQuote.day == day)
    )
    if entry is None:
        raise NotFoundError("Nothing is scheduled on that day.")
    audit_service.record(
        "daily_quote.removed",
        "daily_quote",
        entry.id,
        actor=actor,
        details={"kind": kind, "day": day.isoformat(), "quote_id": entry.quote_id},
    )
    db.session.delete(entry)
    if day == today():
        record_public_change("daily_quote", None, "daily_quote_changed", actor)


def move(
    kind: str, raw_from: Any, raw_to: Any, actor: User, *, replace: bool = False
) -> DailyQuote:
    require(actor, "publish", "Scheduling daily content needs articles.publish.")
    src, dst = _parse_day(raw_from, "from"), _parse_day(raw_to, "to")
    entry = db.session.scalar(
        select(DailyQuote).where(DailyQuote.kind == kind, DailyQuote.day == src)
    )
    if entry is None:
        raise NotFoundError("Nothing is scheduled on that day.")
    target = db.session.scalar(
        select(DailyQuote).where(DailyQuote.kind == kind, DailyQuote.day == dst)
    )
    if target is not None:
        if not replace:
            raise ValidationError(
                f"{dst.isoformat()} already has a scheduled item. Confirm to replace it.",
                details={"replace": ["Already scheduled."]},
            )
        db.session.delete(target)
        db.session.flush()
    entry.day = dst
    db.session.flush()
    audit_service.record(
        "daily_quote.moved",
        "daily_quote",
        entry.id,
        actor=actor,
        details={"kind": kind, "from": src.isoformat(), "to": dst.isoformat()},
    )
    if today() in (src, dst):
        record_public_change("daily_quote", entry.id, "daily_quote_changed", actor)
    return entry


def fill(
    kind: str, raw_start: Any, raw_end: Any, actor: User, *, overwrite: bool = False
) -> dict[str, Any]:
    """Schedule every empty day in a range (a week, month or year) from the eligible
    pool, without repeating a quote within the repeat window."""
    require(actor, "publish", "Scheduling daily content needs articles.publish.")
    if kind not in DAILY_KINDS:
        raise ValidationError("Unknown kind.")
    start, end = _parse_day(raw_start, "from"), _parse_day(raw_end, "to")
    if end < start or (end - start).days > MAX_RANGE_DAYS:
        raise ValidationError(f"Choose a range of at most {MAX_RANGE_DAYS} days.")
    pool = eligible(kind)
    if not pool:
        raise ValidationError(
            "No published quotes are marked eligible for daily content yet.",
        )
    window = settings()["repeat_days"]
    existing = _scheduled_between(
        kind, start - timedelta(days=window), end + timedelta(days=window)
    )
    used_on: dict[int, list[date]] = {}
    for d, e in existing.items():
        used_on.setdefault(e.quote_id, []).append(d)
    filled, skipped = 0, 0
    cursor = start.toordinal()
    d = start
    while d <= end:
        current = existing.get(d)
        if current is not None and not overwrite:
            skipped += 1
            d += timedelta(days=1)
            continue
        choice = None
        for offset in range(len(pool)):
            qid = pool[(cursor + offset) % len(pool)]
            if all(abs((other - d).days) > window for other in used_on.get(qid, []) if other != d):
                choice = qid
                cursor += offset + 1
                break
        if choice is None:
            skipped += 1
            d += timedelta(days=1)
            continue
        if current is not None:
            used_on[current.quote_id] = [x for x in used_on.get(current.quote_id, []) if x != d]
            current.quote_id = choice
        else:
            entry = DailyQuote(
                kind=kind, day=d, quote_id=choice, created_by_id=actor.id, note="Auto-filled"
            )
            db.session.add(entry)
            existing[d] = entry
        used_on.setdefault(choice, []).append(d)
        filled += 1
        d += timedelta(days=1)
    db.session.flush()
    audit_service.record(
        "daily_quote.filled",
        "daily_quote",
        None,
        actor=actor,
        details={"kind": kind, "from": start.isoformat(), "to": end.isoformat(), "filled": filled},
    )
    if start <= today() <= end:
        record_public_change("daily_quote", None, "daily_quote_changed", actor)
    return {"filled": filled, "skipped": skipped, "pool": len(pool)}


def export_rows(kind: str | None, start: date | None, end: date | None) -> list[dict[str, Any]]:
    stmt = select(DailyQuote).order_by(DailyQuote.kind, DailyQuote.day)
    if kind:
        stmt = stmt.where(DailyQuote.kind == kind)
    if start:
        stmt = stmt.where(DailyQuote.day >= start)
    if end:
        stmt = stmt.where(DailyQuote.day <= end)
    return [
        {
            "date": e.day.isoformat(),
            "kind": e.kind,
            "quote": e.quote.external_id and f"ext:{e.quote.external_id}" or e.quote.slug,
            "text": e.quote.text,
            "note": e.note,
        }
        for e in db.session.scalars(stmt.limit(5000))
    ]
