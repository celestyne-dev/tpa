"""Bulk publishing (Publishing Studio): check, then explicitly publish or schedule a selection.

Supported content: articles, quote/affirmation collections (both ``articles``) and courses.
Every item goes through its normal single-item service (``article_admin.publish``,
``courses.admin.publish``) — same readiness rules, permissions, scheduling, site rebuild and
audit entries as publishing one at a time. Each item runs in its own savepoint, so one
failure never blocks or undoes the others, and the response reports every item.

Products are not bulk-publishable: publishing a product that is on sale makes it buyable,
so it stays a one-at-a-time decision in the product editor.

Publishing requires ``confirm: true`` and the exact number of items the person saw
(``expected_count``), so a stale or accidental request publishes nothing.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from ..auth.permissions import Permission as P
from ..auth.rbac import effective_permissions
from ..extensions import db
from ..models import Article, Course, User
from ..utils.errors import APIError, ValidationError
from . import audit_service
from .admin import article_admin
from .courses import admin as course_admin

MAX_ITEMS = 50
TYPES = ("article", "course")


def _flatten(details: Any) -> list[str]:
    if details is None:
        return []
    if isinstance(details, str):
        return [details]
    if isinstance(details, list):
        return [m for d in details for m in _flatten(d)]
    if isinstance(details, dict):
        return [m for v in details.values() for m in _flatten(v)]
    return [str(details)]


def _items(raw: Any) -> list[tuple[str, int]]:
    if not isinstance(raw, list) or not raw:
        raise ValidationError("Choose at least one item.", details={"items": ["Required."]})
    if len(raw) > MAX_ITEMS:
        raise ValidationError(f"Choose at most {MAX_ITEMS} items at a time.")
    out: list[tuple[str, int]] = []
    for entry in raw:
        if not isinstance(entry, dict) or entry.get("type") not in TYPES:
            raise ValidationError("Each item needs a type (article or course) and an id.")
        item_id = entry.get("id")
        if not isinstance(item_id, int) or isinstance(item_id, bool) or item_id < 1:
            raise ValidationError("Each item needs a numeric id.")
        if (entry["type"], item_id) not in out:
            out.append((entry["type"], item_id))
    return out


def _load(kind: str, item_id: int):
    return db.session.get(Article if kind == "article" else Course, item_id)


def _check_one(kind: str, record, actor: User, perms: set[str]) -> dict[str, Any]:
    base = {"type": kind, "id": record.id, "title": record.title, "status": record.status}
    if kind == "article":
        base["content_type"] = record.content_type
        caps = article_admin.capabilities(record, actor)
        if record.status not in ("draft", "scheduled"):
            return {**base, "ready": False, "problems": [f"It is {record.status}."]}
        if not caps["publish"]:
            return {**base, "ready": False, "problems": ["You can't publish this article."]}
        problems = article_admin.publish_readiness(record)
        lines = [f"{field.replace('_id', '')}: {m}" for field, ms in problems.items() for m in ms]
        return {**base, "ready": not lines, "problems": lines}
    if record.status not in ("draft", "scheduled"):
        return {**base, "ready": False, "problems": [f"It is {record.status}."]}
    if P.COURSES_PUBLISH.value not in perms:
        return {**base, "ready": False, "problems": ["You can't publish courses."]}
    state = course_admin.readiness(record)
    issues = [i if isinstance(i, str) else i.get("message", str(i)) for i in state["issues"]]
    return {**base, "ready": bool(state["publishable"]), "problems": issues}


def check(raw_items: Any, actor: User) -> dict[str, Any]:
    perms = effective_permissions(actor)
    results = []
    for kind, item_id in _items(raw_items):
        record = _load(kind, item_id)
        if record is None:
            results.append(
                {"type": kind, "id": item_id, "ready": False, "problems": ["Not found."]}
            )
            continue
        results.append(_check_one(kind, record, actor, perms))
    return {
        "items": results,
        "ready": sum(1 for r in results if r["ready"]),
        "not_ready": sum(1 for r in results if not r["ready"]),
    }


def _parse_when(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise ValidationError(details={"publish_at": ["Use an ISO date and time."]})
    try:
        when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValidationError(details={"publish_at": ["Use an ISO date and time."]}) from exc
    if when.tzinfo is None:
        raise ValidationError(details={"publish_at": ["Include a timezone (UTC)."]})
    return when.astimezone(UTC)


def publish(data: dict[str, Any], actor: User) -> dict[str, Any]:
    items = _items(data.get("items"))
    if data.get("confirm") is not True:
        raise ValidationError(
            "Confirm the publication first.", details={"confirm": ["Must be true."]}
        )
    if data.get("expected_count") != len(items):
        raise ValidationError(
            "The selection changed. Check the items again before publishing.",
            details={"expected_count": [f"Expected {len(items)}."]},
        )
    when = _parse_when(data.get("publish_at"))
    perms = effective_permissions(actor)
    results = []
    for kind, item_id in items:
        record = _load(kind, item_id)
        if record is None:
            results.append({"type": kind, "id": item_id, "ok": False, "message": "Not found."})
            continue
        state = _check_one(kind, record, actor, perms)
        if not state["ready"]:
            results.append({**state, "ok": False, "message": "; ".join(state["problems"])})
            continue
        savepoint = db.session.begin_nested()
        try:
            if kind == "article":
                article_admin.publish(record, when, actor)
            else:
                course_admin.publish(
                    record, {"publish_at": when.isoformat() if when else None}, actor
                )
            db.session.flush()
            savepoint.commit()
            results.append(
                {
                    "type": kind,
                    "id": record.id,
                    "title": record.title,
                    "ok": True,
                    "status": record.status,
                    "published_at": record.published_at.isoformat()
                    if record.published_at
                    else None,
                }
            )
        except APIError as exc:
            savepoint.rollback()
            message = "; ".join(_flatten(exc.details)) or exc.message
            results.append(
                {
                    "type": kind,
                    "id": item_id,
                    "title": state["title"],
                    "ok": False,
                    "message": message,
                }
            )
    audit_service.record(
        "content.bulk_published",
        "bulk",
        None,
        actor=actor,
        details={
            "requested": len(items),
            "published": [f"{r['type']}:{r['id']}" for r in results if r["ok"]][:50],
            "failed": [f"{r['type']}:{r['id']}" for r in results if not r["ok"]][:50],
            "publish_at": when.isoformat() if when else None,
        },
    )
    db.session.commit()
    return {
        "items": results,
        "published": sum(1 for r in results if r["ok"]),
        "failed": sum(1 for r in results if not r["ok"]),
    }
