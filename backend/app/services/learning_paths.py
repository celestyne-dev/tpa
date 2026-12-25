"""Learning paths: ordered selections of existing programmes (Publishing Studio phase 2).

Rules (also in docs/publishing-studio/PROGRESS.md):

- A path only references courses. It never copies lessons, never enrols anyone and never
  grants access: each programme keeps its own free/premium/membership rules, previews,
  downloads and certificates.
- Progress is derived from the learner's existing course enrolments. A programme counts as
  completed when its enrolment has ``completed_at`` (kept even if access later ends).
- Path completion = every *counted* required programme completed. Optional programmes
  never block completion. A required programme that is no longer public (unpublished or
  archived) and that the learner has not completed stops counting, so a curriculum change
  can't make a path impossible; programmes already completed always keep counting.
- The first time a learner meets the rule, ``LearningPathEnrollment.completed_at`` is
  stored and kept if the curriculum changes later. No path certificate is issued.
- Removing a programme that learners of the path have progress in needs an explicit
  confirmation (``confirm_remove``); their course records are never touched.
- Sequential order is guidance: later programmes show as "locked" until earlier required
  ones are complete, but course access itself is unchanged.
"""

from __future__ import annotations

import re
import secrets
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy import update as sql_update

from ..auth.permissions import Permission as P
from ..cms.blocks import validate_blocks
from ..extensions import db
from ..models import (
    Course,
    CourseEnrollment,
    Customer,
    LearningPath,
    LearningPathEnrollment,
    LearningPathItem,
    Topic,
    User,
)
from ..models.learning_paths import PATH_LEVELS, PATH_ORDER_MODES
from ..utils.errors import ConflictError, NotFoundError, ValidationError
from ..utils.validation import SLUG_RE, plain_text_problem, slugify
from . import audit_service
from .courses import admin as course_admin
from .publication_service import record_public_change
from .serializers import iso

MAX_ITEMS = 50
MAX_STAGES = 12
RESERVED_SLUGS = frozenset({"page"})
PLACEHOLDER_RE = re.compile(
    r"\{\{\s*(title|author|topic|audience|publication_date|introduction|"
    r"learning_objectives|call_to_action|edition)\s*\}\}"
)

DETAIL_FIELDS = {
    "title",
    "slug",
    "subtitle",
    "summary",
    "description",
    "introduction",
    "completion_guidance",
    "objectives",
    "skills",
    "audience",
    "stages",
    "level",
    "order_mode",
    "estimated_minutes",
    "category_id",
    "author_id",
    "topic_ids",
    "cover_media_id",
    "thumbnail_media_id",
    "social_image_id",
    "is_featured",
    "seo_title",
    "meta_description",
    "noindex",
}
_TEXT_LIMITS = {
    "title": 200,
    "subtitle": 240,
    "summary": 400,
    "seo_title": 200,
    "meta_description": 320,
}
_LONG_TEXT = {"introduction": 5000, "completion_guidance": 5000}


def _now() -> datetime:
    return datetime.now(UTC)


def require(actor: User, *perms: P) -> None:
    course_admin.require(actor, *perms)


def can(actor: User) -> dict[str, bool]:
    from ..auth.rbac import effective_permissions

    granted = effective_permissions(actor)
    return {
        "create": P.COURSES_CREATE.value in granted,
        "edit": P.COURSES_EDIT.value in granted,
        "publish": P.COURSES_PUBLISH.value in granted,
        "archive": P.COURSES_ARCHIVE.value in granted,
    }


def get_path(path_id: int) -> LearningPath:
    path = db.session.get(LearningPath, path_id)
    if path is None:
        raise NotFoundError("Learning path not found.")
    return path


def placeholders_in(*values: Any) -> list[str]:
    """Template placeholders still present (``{{ topic }}``…), for publication checks."""
    found: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, str):
            found.extend(m.group(1) for m in PLACEHOLDER_RE.finditer(value))
        elif isinstance(value, dict):
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)

    for v in values:
        walk(v)
    return sorted(set(found))


# ---- derived values ---------------------------------------------------------------------


def _course_public(course: Course) -> bool:
    return course.status == "published"


def total_minutes(path: LearningPath) -> int:
    if path.estimated_minutes:
        return path.estimated_minutes
    return sum(course_admin.total_minutes(i.course) for i in path.items if _course_public(i.course))


def course_warnings(course: Course) -> list[str]:
    out = []
    if course.status == "archived":
        out.append("archived: not shown to new learners")
    elif course.status in ("draft", "scheduled"):
        out.append("not published yet: hidden on the public path")
    if course.availability == "coming_soon":
        out.append("coming soon: learners can't start it yet")
    if course.access_type == "premium":
        out.append("premium: learners need to buy it or hold a membership")
    return out


def readiness(path: LearningPath) -> dict[str, Any]:
    issues: list[str] = []
    warnings: list[str] = []
    if not path.items:
        issues.append("Add at least one programme.")
    if not path.summary.strip():
        issues.append("Add a short description (shown in the directory and search results).")
    for item in path.items:
        c = item.course
        if item.required and c.status != "published":
            issues.append(
                f"Required programme “{c.title}” is {c.status}; publish it or make it optional."
            )
        for w in course_warnings(c):
            warnings.append(f"“{c.title}”: {w}.")
    if not path.objectives:
        warnings.append("List the learning objectives.")
    leftover = placeholders_in(
        path.title,
        path.subtitle,
        path.summary,
        path.description,
        path.introduction,
        path.completion_guidance,
        path.objectives,
        path.skills,
        path.audience,
    )
    if leftover:
        issues.append("Replace the template placeholders: " + ", ".join(leftover) + ".")
    return {"publishable": not issues, "issues": issues, "warnings": warnings}


def _learner_counts(path_ids: list[int]) -> dict[int, int]:
    if not path_ids:
        return {}
    rows = db.session.execute(
        select(LearningPathEnrollment.path_id, func.count())
        .where(LearningPathEnrollment.path_id.in_(path_ids))
        .group_by(LearningPathEnrollment.path_id)
    ).all()
    return dict(rows)


def _image(media_id: int | None):
    from .courses.public import _image as course_image

    return course_image(media_id)


def path_summary(path: LearningPath, learners: int | None = None) -> dict[str, Any]:
    return {
        "id": path.id,
        "slug": path.slug,
        "title": path.title,
        "status": path.status,
        "level": path.level,
        "order_mode": path.order_mode,
        "programme_count": len(path.items),
        "required_count": sum(1 for i in path.items if i.required),
        "is_featured": path.is_featured,
        "published_at": iso(path.published_at),
        "updated_at": iso(path.updated_at),
        "learners": learners or 0,
        "thumbnail": _image(path.thumbnail_media_id or path.cover_media_id),
    }


def _item_admin(item: LearningPathItem) -> dict[str, Any]:
    c = item.course
    return {
        "id": item.id,
        "course_id": c.id,
        "course": {
            "id": c.id,
            "slug": c.slug,
            "title": c.title,
            "status": c.status,
            "format": c.format,
            "access_type": c.access_type,
            "availability": c.availability,
        },
        "position": item.position,
        "stage_key": item.stage_key,
        "required": item.required,
        "note": item.note,
        "warnings": course_warnings(c),
    }


def path_detail(path: LearningPath, actor: User) -> dict[str, Any]:
    data = {k: getattr(path, k) for k in DETAIL_FIELDS - {"topic_ids"}}
    data.update(
        id=path.id,
        public_id=path.public_id,
        topic_ids=sorted(t.id for t in path.topics),
        status=path.status,
        published_at=iso(path.published_at),
        first_published_at=iso(path.first_published_at),
        archived_at=iso(path.archived_at),
        lock_version=path.lock_version,
        updated_at=iso(path.updated_at),
        items=[_item_admin(i) for i in path.items],
        total_minutes=total_minutes(path),
        readiness=readiness(path),
        learners=_learner_counts([path.id]).get(path.id, 0),
        can=can(actor),
        public_url=f"/learning-paths/{path.slug}",
    )
    return data


def list_paths(args: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    stmt = select(LearningPath)
    if args.get("status") in ("draft", "scheduled", "published", "archived"):
        stmt = stmt.where(LearningPath.status == args["status"])
    elif args.get("status") != "all":
        stmt = stmt.where(LearningPath.status != "archived")
    if args.get("level") in PATH_LEVELS:
        stmt = stmt.where(LearningPath.level == args["level"])
    if q := (args.get("q") or "").strip()[:100]:
        like = f"%{q.lower()}%"
        stmt = stmt.where(func.lower(LearningPath.title).like(like) | LearningPath.slug.like(like))
    if str(args.get("course_id") or "").isdigit():
        stmt = stmt.where(
            LearningPath.id.in_(
                select(LearningPathItem.path_id).where(
                    LearningPathItem.course_id == int(args["course_id"])
                )
            )
        )
    total = db.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    page, size = args.get("page", 1), args.get("page_size", 25)
    paths = db.session.scalars(
        stmt.order_by(LearningPath.updated_at.desc(), LearningPath.id.desc())
        .limit(size)
        .offset((page - 1) * size)
    ).all()
    counts = _learner_counts([p.id for p in paths])
    return [path_summary(p, counts.get(p.id)) for p in paths], {
        "page": page,
        "page_size": size,
        "total": total,
    }


def course_choices(q: str, limit: int = 20) -> list[dict[str, Any]]:
    """Programmes that can be added (archived ones are shown but flagged)."""
    stmt = select(Course)
    if q := (q or "").strip()[:100]:
        like = f"%{q.lower()}%"
        stmt = stmt.where(func.lower(Course.title).like(like) | Course.slug.like(like))
    rows = db.session.scalars(stmt.order_by(Course.title).limit(limit)).all()
    return [
        {
            "id": c.id,
            "slug": c.slug,
            "title": c.title,
            "status": c.status,
            "format": c.format,
            "access_type": c.access_type,
            "warnings": course_warnings(c),
        }
        for c in rows
    ]


def paths_using(course: Course) -> list[dict[str, Any]]:
    rows = db.session.scalars(
        select(LearningPath)
        .join(LearningPathItem, LearningPathItem.path_id == LearningPath.id)
        .where(LearningPathItem.course_id == course.id)
        .order_by(LearningPath.title)
    ).all()
    return [{"id": p.id, "title": p.title, "slug": p.slug, "status": p.status} for p in rows]


# ---- validation -------------------------------------------------------------------------


def _clean(data: dict[str, Any], path: LearningPath | None) -> dict[str, Any]:
    errors: dict[str, Any] = {}
    unknown = set(data) - DETAIL_FIELDS - {"lock_version", "items", "confirm_remove"}
    if unknown:
        errors["_unknown"] = [f"Unknown field(s): {', '.join(sorted(unknown))}."]
    clean: dict[str, Any] = {}
    for field, limit in {**_TEXT_LIMITS, **_LONG_TEXT}.items():
        if field not in data:
            continue
        value = data[field]
        if value is None and field in ("seo_title", "meta_description"):
            clean[field] = None
            continue
        if not isinstance(value, str):
            errors[field] = ["Must be text."]
            continue
        value = value.strip()
        if field == "title" and not value:
            errors[field] = ["A title is required."]
        elif len(value) > limit:
            errors[field] = [f"At most {limit} characters."]
        elif field not in _LONG_TEXT and (problem := plain_text_problem(value)):
            errors[field] = [problem]
        elif field in _LONG_TEXT and "<" in value and re.search(r"<\s*[a-zA-Z/!]", value):
            errors[field] = ["Use plain text (no HTML)."]
        clean[field] = value or (None if field in ("seo_title", "meta_description") else "")
    if "slug" in data:
        slug = data["slug"]
        if not isinstance(slug, str) or not SLUG_RE.match(slug) or len(slug) > 200:
            errors["slug"] = ["Use lowercase letters, numbers and hyphens."]
        elif slug in RESERVED_SLUGS:
            errors["slug"] = ["This address is used by the site; choose another."]
        elif path is not None and path.first_published_at and slug != path.slug:
            errors["slug"] = ["Published learning paths keep their address so links keep working."]
        elif db.session.scalar(
            select(LearningPath.id).where(
                LearningPath.slug == slug, LearningPath.id != (path.id if path else 0)
            )
        ):
            errors["slug"] = ["Another learning path already uses this address."]
        else:
            clean["slug"] = slug
    if "description" in data:
        try:
            clean["description"] = validate_blocks(data["description"])
        except ValidationError as exc:
            errors["description"] = (
                exc.details.get("body") if isinstance(exc.details, dict) else [exc.message]
            )
    for field in ("objectives", "skills", "audience"):
        if field in data:
            clean[field] = course_admin._text_list(data[field], field, errors)
    for field, choices in (("level", PATH_LEVELS), ("order_mode", PATH_ORDER_MODES)):
        if field in data:
            if data[field] not in choices:
                errors[field] = [f"Choose one of: {', '.join(choices)}."]
            else:
                clean[field] = data[field]
    for field in ("is_featured", "noindex"):
        if field in data:
            if not isinstance(data[field], bool):
                errors[field] = ["Must be true or false."]
            else:
                clean[field] = data[field]
    if "estimated_minutes" in data:
        clean["estimated_minutes"] = course_admin._positive(
            data["estimated_minutes"], "estimated_minutes", errors, 100000
        )
    for field in (
        "category_id",
        "author_id",
        "cover_media_id",
        "thumbnail_media_id",
        "social_image_id",
    ):
        if field in data:
            value = data[field]
            if value is not None and (not isinstance(value, int) or isinstance(value, bool)):
                errors[field] = ["Choose an item from the list."]
            else:
                clean[field] = value
    if "topic_ids" in data:
        ids = data["topic_ids"]
        if (
            not isinstance(ids, list)
            or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids)
            or len(ids) > 10
        ):
            errors["topic_ids"] = ["Choose at most 10 topics."]
        else:
            clean["topic_ids"] = list(dict.fromkeys(ids))
    if "stages" in data:
        clean["stages"] = _clean_stages(data["stages"], errors)
    stage_keys = {s["key"] for s in clean.get("stages", path.stages if path else [])}
    if "items" in data:
        clean["items"] = _clean_items(data["items"], stage_keys, errors)
    refs = {
        k: clean[k]
        for k in ("cover_media_id", "social_image_id", "author_id", "category_id", "topic_ids")
        if k in clean
    }
    course_admin._check_refs(refs, None, errors)
    if clean.get("thumbnail_media_id"):
        from .admin.media_admin import media_ref_problems

        for key, problem in media_ref_problems(
            {"thumbnail_media_id": clean["thumbnail_media_id"]}
        ).items():
            errors[key] = [problem]
    if errors:
        raise ValidationError("Some fields need attention.", details=errors)
    return clean


def _clean_stages(value: Any, errors: dict) -> list[dict[str, str]]:
    if not isinstance(value, list) or len(value) > MAX_STAGES:
        errors["stages"] = [f"Use a list of at most {MAX_STAGES} stages."]
        return []
    out, seen = [], set()
    for n, stage in enumerate(value):
        if not isinstance(stage, dict):
            errors["stages"] = ["Each stage needs a title."]
            continue
        title = str(stage.get("title") or "").strip()
        key = str(stage.get("key") or slugify(title) or f"stage-{n + 1}")[:60]
        description = str(stage.get("description") or "").strip()
        if not title or len(title) > 120 or plain_text_problem(title):
            errors["stages"] = [f"Stage {n + 1}: a plain-text title of at most 120 characters."]
        elif len(description) > 500 or (description and plain_text_problem(description)):
            errors["stages"] = [
                f"Stage {n + 1}: description is plain text, at most 500 characters."
            ]
        elif not SLUG_RE.match(key) or key in seen:
            errors["stages"] = [
                f"Stage {n + 1}: the key must be unique (letters, numbers, hyphens)."
            ]
        else:
            seen.add(key)
            out.append({"key": key, "title": title, "description": description})
    return out


def _clean_items(value: Any, stage_keys: set[str], errors: dict) -> list[dict[str, Any]]:
    if not isinstance(value, list) or len(value) > MAX_ITEMS:
        errors["items"] = [f"Use a list of at most {MAX_ITEMS} programmes."]
        return []
    out, seen = [], set()
    for n, item in enumerate(value):
        where = f"Programme {n + 1}"
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("course_id"), int)
            or isinstance(item.get("course_id"), bool)
        ):
            errors["items"] = [f"{where}: choose a programme."]
            continue
        course = db.session.get(Course, item["course_id"])
        if course is None:
            errors["items"] = [f"{where}: that programme does not exist."]
            continue
        if course.id in seen:
            errors["items"] = [
                f"“{course.title}” is already in this path; each programme can appear once."
            ]
            continue
        seen.add(course.id)
        stage = item.get("stage_key") or None
        if stage is not None and stage not in stage_keys:
            errors["items"] = [f"{where}: unknown stage “{stage}”."]
            continue
        note = str(item.get("note") or "").strip()
        if len(note) > 500 or (note and plain_text_problem(note)):
            errors["items"] = [f"{where}: the note is plain text of at most 500 characters."]
            continue
        required = item.get("required", True)
        if not isinstance(required, bool):
            errors["items"] = [f"{where}: required must be true or false."]
            continue
        out.append({"course_id": course.id, "stage_key": stage, "required": required, "note": note})
    return out


def _progress_conflicts(path: LearningPath, keep: set[int]) -> list[dict[str, Any]]:
    """Programmes being removed in which learners of this path have course progress."""
    removed = [i.course for i in path.items if i.course_id not in keep]
    if not removed or path.id is None:
        return []
    out = []
    for course in removed:
        n = db.session.scalar(
            select(func.count())
            .select_from(CourseEnrollment)
            .join(
                LearningPathEnrollment,
                (LearningPathEnrollment.customer_id == CourseEnrollment.customer_id)
                & (LearningPathEnrollment.path_id == path.id),
            )
            .where(
                CourseEnrollment.course_id == course.id,
                or_(
                    CourseEnrollment.progress_percent > 0,
                    CourseEnrollment.completed_at.is_not(None),
                ),
            )
        )
        if n:
            out.append({"course_id": course.id, "title": course.title, "learners": n})
    return out


def _apply(
    path: LearningPath, clean: dict[str, Any], confirm_remove: list[int] | None = None
) -> None:
    items = clean.pop("items", None)
    for key, value in clean.items():
        if key == "topic_ids":
            path.topics = (
                list(db.session.scalars(select(Topic).where(Topic.id.in_(value)))) if value else []
            )
        else:
            setattr(path, key, value)
    if items is not None:
        keep = {i["course_id"] for i in items}
        conflicts = [
            c
            for c in _progress_conflicts(path, keep)
            if c["course_id"] not in set(confirm_remove or [])
        ]
        if conflicts:
            raise ConflictError(
                "Learners of this path have progress in programmes you are removing. Their "
                "course records stay; confirm the removal to continue.",
                details={"code": "progress_in_removed", "programmes": conflicts},
            )
        # Two-step renumbering keeps (path, position) unique while reordering.
        existing = {i.course_id: i for i in path.items}
        for i in path.items:
            if i.course_id not in keep:
                path.items.remove(i)
        db.session.flush()
        for n, i in enumerate(path.items):
            i.position = 10000 + n
        db.session.flush()
        new_items = []
        for n, data in enumerate(items):
            row = existing.get(data["course_id"]) or LearningPathItem(course_id=data["course_id"])
            row.position, row.stage_key, row.required, row.note = (
                n,
                data["stage_key"],
                data["required"],
                data["note"],
            )
            new_items.append(row)
        path.items[:] = new_items
    if clean.get("stages") is not None or items is not None:
        keys = {s["key"] for s in path.stages}
        for i in path.items:
            if i.stage_key and i.stage_key not in keys:
                i.stage_key = None


def _snapshot(path: LearningPath) -> dict[str, Any]:
    data = {k: getattr(path, k) for k in DETAIL_FIELDS - {"topic_ids"}}
    data["topic_ids"] = sorted(t.id for t in path.topics)
    data["items"] = [[i.course_id, i.stage_key, i.required] for i in path.items]
    return data


def _touch_public(path: LearningPath, reason: str, actor: User | None) -> None:
    if path.status == "published":
        record_public_change("learning_path", path.id, reason, actor)


# ---- commands ---------------------------------------------------------------------------


def unique_slug(base: str) -> str:
    base = (slugify(base) or "learning-path")[:190]
    slug, n = base, 2
    while slug in RESERVED_SLUGS or db.session.scalar(
        select(LearningPath.id).where(LearningPath.slug == slug)
    ):
        slug, n = f"{base}-{n}", n + 1
    return slug


def create(data: dict[str, Any], actor: User) -> LearningPath:
    require(actor, P.COURSES_CREATE)
    if not isinstance(data, dict):
        raise ValidationError("Send a JSON object.")
    data = dict(data)
    if not isinstance(data.get("title"), str) or not data["title"].strip():
        raise ValidationError(
            "Some fields need attention.", details={"title": ["A title is required."]}
        )
    if "slug" not in data:
        data["slug"] = unique_slug(data["title"])
    clean = _clean(data, None)
    path = LearningPath(
        public_id=secrets.token_hex(8), created_by_id=actor.id, updated_by_id=actor.id
    )
    db.session.add(path)
    _apply(path, clean)
    db.session.flush()
    audit_service.record(
        "learning_path.created",
        "learning_path",
        path.id,
        actor=actor,
        details={"title": path.title},
    )
    return path


def update(path: LearningPath, data: dict[str, Any], actor: User) -> LearningPath:
    require(actor, P.COURSES_EDIT)
    if not isinstance(data, dict):
        raise ValidationError("Send a JSON object.")
    if path.status == "archived":
        raise ConflictError("Restore this learning path before editing it.")
    lock = data.get("lock_version")
    if lock is not None and lock != path.lock_version:
        raise ConflictError(
            "Someone else saved this learning path while you were editing.",
            details={"code": "edit_conflict", "lock_version": path.lock_version},
        )
    confirm = data.get("confirm_remove") or []
    if not isinstance(confirm, list):
        raise ValidationError(details={"confirm_remove": ["Use a list of programme ids."]})
    clean = _clean(data, path)
    if path.status == "published" and "items" in clean:
        required_unpublished = [
            db.session.get(Course, i["course_id"]).title
            for i in clean["items"]
            if i["required"] and db.session.get(Course, i["course_id"]).status != "published"
        ]
        if required_unpublished:
            raise ValidationError(
                "A published path can only require published programmes.",
                details={
                    "items": [
                        f"“{t}” isn't published; add it as optional." for t in required_unpublished
                    ]
                },
            )
    before = _snapshot(path)
    _apply(path, clean, confirm)
    path.updated_by_id = actor.id
    path.lock_version += 1
    db.session.flush()
    changes = audit_service.changed_fields(before, _snapshot(path))
    if changes:
        audit_service.record(
            "learning_path.updated", "learning_path", path.id, actor=actor, details=changes
        )
        _touch_public(path, "learning_path_updated", actor)
    return path


def publish(path: LearningPath, data: dict[str, Any], actor: User) -> LearningPath:
    require(actor, P.COURSES_PUBLISH)
    if path.status == "archived":
        raise ConflictError("Restore this learning path before publishing it.")
    state = readiness(path)
    if not state["publishable"]:
        raise ValidationError(
            "This learning path isn't ready to publish.", details={"readiness": state["issues"]}
        )
    errors: dict[str, Any] = {}
    from .commerce.product_admin import _parse_dt

    at = _parse_dt((data or {}).get("publish_at"), "publish_at", errors)
    if errors:
        raise ValidationError(details=errors)
    now = _now()
    if at is not None and at > now:
        path.status, path.published_at = "scheduled", at
        action = "learning_path.scheduled"
    else:
        path.status, path.published_at = "published", now
        path.first_published_at = path.first_published_at or now
        action = "learning_path.published"
        record_public_change("learning_path", path.id, "learning_path_published", actor)
    path.lock_version += 1
    path.updated_by_id = actor.id
    audit_service.record(
        action,
        "learning_path",
        path.id,
        actor=actor,
        details={"published_at": iso(path.published_at)},
    )
    return path


def unpublish(path: LearningPath, actor: User) -> LearningPath:
    require(actor, P.COURSES_PUBLISH)
    if path.status not in ("published", "scheduled"):
        raise ConflictError("This learning path is not published or scheduled.")
    was_public = path.status == "published"
    path.status = "draft"
    path.lock_version += 1
    if was_public:
        record_public_change("learning_path", path.id, "learning_path_unpublished", actor)
    audit_service.record("learning_path.unpublished", "learning_path", path.id, actor=actor)
    return path


def archive(path: LearningPath, actor: User) -> LearningPath:
    require(actor, P.COURSES_ARCHIVE)
    if path.status == "archived":
        return path
    was_public = path.status == "published"
    path.status, path.archived_at = "archived", _now()
    path.lock_version += 1
    if was_public:
        record_public_change("learning_path", path.id, "learning_path_archived", actor)
    audit_service.record("learning_path.archived", "learning_path", path.id, actor=actor)
    return path


def restore(path: LearningPath, actor: User) -> LearningPath:
    require(actor, P.COURSES_ARCHIVE)
    if path.status != "archived":
        raise ConflictError("Only archived learning paths can be restored.")
    path.status, path.archived_at = "draft", None
    path.lock_version += 1
    audit_service.record("learning_path.restored", "learning_path", path.id, actor=actor)
    return path


def delete(path: LearningPath, actor: User) -> None:
    require(actor, P.COURSES_ARCHIVE)
    if path.first_published_at is not None:
        raise ConflictError("Published learning paths can't be deleted; archive them instead.")
    if _learner_counts([path.id]).get(path.id):
        raise ConflictError("Learners have started this path; archive it instead.")
    audit_service.record(
        "learning_path.deleted",
        "learning_path",
        path.id,
        actor=actor,
        details={"title": path.title},
    )
    db.session.delete(path)


def duplicate(path: LearningPath, actor: User) -> LearningPath:
    """A draft copy with the same curriculum (no learners)."""
    require(actor, P.COURSES_CREATE)
    copy = LearningPath(
        public_id=secrets.token_hex(8),
        slug=unique_slug(f"{path.slug}-copy"),
        title=f"{path.title} (copy)"[:200],
        created_by_id=actor.id,
        updated_by_id=actor.id,
    )
    for field in DETAIL_FIELDS - {"title", "slug", "topic_ids", "is_featured"}:
        setattr(copy, field, getattr(path, field))
    copy.topics = list(path.topics)
    copy.items = [
        LearningPathItem(
            course_id=i.course_id,
            position=i.position,
            stage_key=i.stage_key,
            required=i.required,
            note=i.note,
        )
        for i in path.items
    ]
    db.session.add(copy)
    db.session.flush()
    audit_service.record(
        "learning_path.duplicated", "learning_path", copy.id, actor=actor, details={"from": path.id}
    )
    return copy


def publish_due(now: datetime | None = None) -> dict[str, list]:
    now = now or _now()
    published, failed = [], []
    due = db.session.scalars(
        select(LearningPath.id).where(
            LearningPath.status == "scheduled", LearningPath.published_at <= now
        )
    ).all()
    for path_id in due:
        try:
            with db.session.begin_nested():
                result = db.session.execute(
                    sql_update(LearningPath)
                    .where(LearningPath.id == path_id, LearningPath.status == "scheduled")
                    .values(status="published", lock_version=LearningPath.lock_version + 1)
                )
                if result.rowcount != 1:
                    continue
                path = db.session.get(LearningPath, path_id)
                db.session.refresh(path)
                path.first_published_at = path.first_published_at or path.published_at
                record_public_change("learning_path", path.id, "scheduled_published", None)
                audit_service.record(
                    "learning_path.published",
                    "learning_path",
                    path.id,
                    details={"by": "scheduler", "published_at": iso(path.published_at)},
                )
                published.append(path.slug)
        except Exception as exc:  # keep going; visible in the audit log
            failed.append(path_id)
            audit_service.record(
                "scheduler.failed", "learning_path", path_id, details={"error": type(exc).__name__}
            )
    return {"published": published, "failed": failed}


# ---- public -----------------------------------------------------------------------------


def _stage_titles(path: LearningPath) -> dict[str, dict[str, str]]:
    return {s["key"]: s for s in path.stages or []}


def public_card(path: LearningPath) -> dict[str, Any]:
    visible = [i for i in path.items if _course_public(i.course)]
    return {
        "slug": path.slug,
        "title": path.title,
        "subtitle": path.subtitle,
        "summary": path.summary,
        "cover": _image(path.cover_media_id),
        "thumbnail": _image(path.thumbnail_media_id or path.cover_media_id),
        "level": path.level,
        "programme_count": len(visible),
        "total_minutes": total_minutes(path),
        "featured": path.is_featured,
        "formats": sorted({i.course.format for i in visible}),
        "published_at": iso(path.first_published_at or path.published_at),
    }


def public_detail(path: LearningPath) -> dict[str, Any]:
    from .courses.public import course_card

    stages = _stage_titles(path)
    curriculum = []
    hidden = 0
    for item in path.items:
        if not _course_public(item.course):
            hidden += 1
            continue
        curriculum.append(
            {
                "position": len(curriculum) + 1,
                "required": item.required,
                "note": item.note,
                "stage": stages.get(item.stage_key) if item.stage_key else None,
                "course": course_card(item.course),
            }
        )
    seo_image = _image(path.social_image_id) or _image(path.cover_media_id)
    return {
        **public_card(path),
        "description": path.description,
        "introduction": path.introduction,
        "completion_guidance": path.completion_guidance,
        "objectives": path.objectives,
        "skills": path.skills,
        "audience": path.audience,
        "order_mode": path.order_mode,
        "stages": path.stages,
        "curriculum": curriculum,
        "unavailable_count": hidden,
        "required_count": sum(1 for c in curriculum if c["required"]),
        "author": {"name": path.author.display_name, "slug": path.author.slug}
        if path.author is not None and path.author.status == "active"
        else None,
        "category": {"slug": path.category.slug, "name": path.category.name}
        if path.category and path.category.is_active
        else None,
        "topics": [{"slug": t.slug, "name": t.name} for t in path.topics if t.status == "active"],
        "seo": {
            "title": path.seo_title or path.title,
            "description": path.meta_description or path.summary,
            "image": seo_image,
            "noindex": path.noindex,
        },
        "updated_at": iso(path.updated_at),
        "related": related(path),
    }


def published_by_slug(slug: str) -> LearningPath:
    path = db.session.scalar(select(LearningPath).where(LearningPath.slug == slug))
    if path is None or path.status != "published":
        raise NotFoundError("Learning path not found.")
    return path


def list_public(args: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    stmt = select(LearningPath).where(LearningPath.status == "published")
    if args.get("level") in PATH_LEVELS:
        stmt = stmt.where(LearningPath.level == args["level"])
    rows = db.session.scalars(
        stmt.order_by(LearningPath.is_featured.desc(), LearningPath.published_at.desc())
    ).all()
    return [public_card(p) for p in rows], {"total": len(rows)}


def related(path: LearningPath, limit: int = 3) -> list[dict[str, Any]]:
    topic_ids = {t.id for t in path.topics}
    course_ids = {i.course_id for i in path.items}
    scored = []
    for other in db.session.scalars(
        select(LearningPath).where(LearningPath.status == "published", LearningPath.id != path.id)
    ):
        score = len(topic_ids & {t.id for t in other.topics}) * 2
        score += len(course_ids & {i.course_id for i in other.items})
        score += 1 if path.category_id and other.category_id == path.category_id else 0
        if score:
            scored.append((score, other))
    scored.sort(key=lambda s: (-s[0], s[1].title))
    return [public_card(p) for _s, p in scored[:limit]]


def sitemap_entries() -> list[dict[str, Any]]:
    rows = db.session.execute(
        select(LearningPath.slug, LearningPath.updated_at).where(
            LearningPath.status == "published", LearningPath.noindex.is_(False)
        )
    ).all()
    return [{"path": f"/learning-paths/{slug}", "lastmod": iso(updated)} for slug, updated in rows]


def published_count() -> int:
    return (
        db.session.scalar(
            select(func.count(LearningPath.id)).where(LearningPath.status == "published")
        )
        or 0
    )


# ---- learner ------------------------------------------------------------------------------


def _item_state(customer: Customer, course: Course) -> dict[str, Any]:
    from .courses import learning

    enrollment = learning.enrollment_for(customer, course)
    if enrollment is not None and enrollment.completed_at is not None:
        return {"state": "completed", "progress": 100, "completed_at": iso(enrollment.completed_at)}
    if course.status not in ("published", "archived") or (
        course.status == "archived" and enrollment is None
    ):
        return {"state": "unavailable", "progress": 0}
    if enrollment is not None:
        access = learning.access_state(enrollment, customer)
        if access != "active":
            return {
                "state": "access_ended",
                "progress": enrollment.progress_percent,
                "access": access,
            }
        return {"state": "in_progress", "progress": enrollment.progress_percent}
    if course.availability != "available":
        return {"state": "unavailable", "progress": 0, "reason": "coming_soon"}
    if course.access_type == "premium" and learning.product_entitlement(customer, course) is None:
        return {"state": "needs_access", "progress": 0}
    return {"state": "not_started", "progress": 0}


def progress_for(customer: Customer, path: LearningPath) -> dict[str, Any]:
    """Path progress derived from course enrolments (no lesson records of its own)."""
    from .courses import learning
    from .courses.public import course_card

    learning.sync(customer)  # purchases and memberships become course enrolments first
    enrollment = db.session.scalar(
        select(LearningPathEnrollment).where(
            LearningPathEnrollment.customer_id == customer.id,
            LearningPathEnrollment.path_id == path.id,
        )
    )
    items, counted, done = [], 0, 0
    blocked = False
    next_item = None
    for item in path.items:
        course = item.course
        state = _item_state(customer, course)
        completed = state["state"] == "completed"
        counts = item.required and (completed or state["state"] != "unavailable")
        if counts:
            counted += 1
            done += 1 if completed else 0
        locked = path.order_mode == "sequential" and blocked and state["state"] == "not_started"
        if item.required and not completed and state["state"] != "unavailable":
            blocked = True
        entry = {
            "course": course_card(course)
            if course.status in ("published", "archived")
            else {"slug": None, "title": course.title},
            "required": item.required,
            "stage_key": item.stage_key,
            "note": item.note,
            "locked": locked,
            **state,
        }
        if (
            next_item is None
            and not completed
            and not locked
            and state["state"] in ("in_progress", "not_started", "needs_access")
        ):
            next_item = entry["course"].get("slug")
        items.append(entry)
    percent = round(100 * done / counted) if counted else 0
    complete = counted > 0 and done == counted
    if enrollment is not None:
        if complete and enrollment.completed_at is None:
            enrollment.completed_at = _now()
        enrollment.last_viewed_at = _now()
    return {
        "path": {"slug": path.slug, "title": path.title, "order_mode": path.order_mode},
        "started": enrollment is not None,
        "started_at": iso(enrollment.started_at) if enrollment else None,
        "completed": bool(enrollment and enrollment.completed_at) or complete,
        "completed_at": iso(enrollment.completed_at)
        if enrollment and enrollment.completed_at
        else None,
        "percent": percent,
        "required_total": counted,
        "required_completed": done,
        "next": next_item,
        "items": items,
        "rules": "The path is complete when every required programme is complete. Optional "
        "programmes are extra and never block completion. Starting a path does not enrol you "
        "in its programmes or give access to paid ones.",
    }


def start(customer: Customer, path: LearningPath) -> tuple[LearningPathEnrollment, bool]:
    if customer.status != "active":
        raise ConflictError("Your account can't start learning paths right now.")
    existing = db.session.scalar(
        select(LearningPathEnrollment).where(
            LearningPathEnrollment.customer_id == customer.id,
            LearningPathEnrollment.path_id == path.id,
        )
    )
    if existing is not None:
        return existing, False
    row = LearningPathEnrollment(customer_id=customer.id, path_id=path.id)
    db.session.add(row)
    db.session.flush()
    return row, True


def my_paths(customer: Customer) -> list[dict[str, Any]]:
    rows = db.session.scalars(
        select(LearningPathEnrollment)
        .where(LearningPathEnrollment.customer_id == customer.id)
        .order_by(LearningPathEnrollment.started_at.desc())
    ).all()
    out = []
    for row in rows:
        path = row.path
        if path.status not in ("published", "archived"):
            continue
        p = progress_for(customer, path)
        out.append(
            {
                "slug": path.slug,
                "title": path.title,
                "status": path.status,
                "percent": p["percent"],
                "completed": p["completed"],
                "next": p["next"],
                "required_total": p["required_total"],
                "required_completed": p["required_completed"],
                "thumbnail": _image(path.thumbnail_media_id or path.cover_media_id),
            }
        )
    return out
