"""Learning path imports (``tpa.learning-path/1``) into a draft path, and exports.

One path as Markdown with YAML front matter (the body is the full description), as JSON
(``description_markdown``), or either inside a ZIP with its cover/thumbnail images.

Programmes are referenced, never created: ``programmes: [{course: <slug> | "id:<public
id>", stage: <stage key>, required: true, note: …}]``. Every reference must resolve to an
existing course; duplicates are refused; unpublished, archived and coming-soon programmes
are reported. The path is created as a **draft** through ``learning_paths.create``: imports
never publish, never enrol learners and never grant access to courses.
"""

from __future__ import annotations

import posixpath
from typing import Any

import yaml
from sqlalchemy import select

from ...auth.permissions import Permission as P
from ...extensions import db
from ...models import Course, LearningPath, LearningPathEnrollment, MediaAsset, User
from ...utils.errors import ValidationError
from .. import audit_service
from .. import learning_paths as paths
from ..admin import media_admin
from . import markdown as md
from .articles import _flatten
from .engine import Item, Parsed, register
from .package import MAX_IMAGE_BYTES, Package, as_list, load_json, split_front_matter

SCHEMA = "tpa.learning-path/1"
IMAGE_TYPES = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif")
TEMP = 2_000_000_000
FIELDS = (
    "subtitle",
    "summary",
    "introduction",
    "completion_guidance",
    "objectives",
    "skills",
    "audience",
    "level",
    "order_mode",
    "estimated_minutes",
    "seo_title",
    "meta_description",
)
KNOWN = {
    "schema",
    "mode",
    "title",
    "slug",
    "description_markdown",
    "stages",
    "programmes",
    "cover",
    "thumbnail",
    "status",
    "publish_at",
    "featured",
    *FIELDS,
}


class LearningPathImporter:
    kind = "learning_path"
    label = "Learning paths"
    required_permissions = (P.COURSES_CREATE.value,)
    undo_any_permission = P.COURSES_EDIT.value
    templates = [
        {"name": "learning-path-example.md", "label": "Learning path (Markdown)"},
        {"name": "learning-path-example.json", "label": "Learning path (JSON)"},
    ]

    def check_slug(self, slug: str) -> str | None:
        if slug in paths.RESERVED_SLUGS:
            return f'"{slug}" is used by the site.'
        if db.session.scalar(select(LearningPath.id).where(LearningPath.slug == slug)):
            return f'"{slug}" is already used by another learning path.'
        return None

    def parse(self, package: Package, actor: User) -> Parsed:
        parsed = Parsed()
        item = Item(index=0, type="learning_path")
        parsed.items.append(item)
        docs = [p for p in package.files if p.lower().endswith((".md", ".markdown", ".json"))]
        if len(docs) != 1:
            item.errors.append("A learning path package holds exactly one .md or .json file.")
            return parsed
        source = item.source = docs[0]
        try:
            text = package.text(source)
            if source.endswith(".json"):
                meta = load_json(text, source)
                if not isinstance(meta, dict):
                    raise ValidationError("The JSON must be an object.")
                body_md = str(meta.get("description_markdown") or "")
            else:
                meta, body_md = split_front_matter(text)
        except ValidationError as exc:
            item.errors.append(exc.message)
            return parsed
        if meta.get("schema") != SCHEMA:
            item.errors.append(f"schema must be {SCHEMA}.")
        if meta.get("mode") not in (None, "create"):
            item.errors.append("Only mode: create is supported (existing paths are never changed).")
        unknown = sorted(set(meta) - KNOWN)
        if unknown:
            item.warnings.append("Ignored unknown fields: " + ", ".join(unknown))
        for ignored in ("status", "publish_at", "featured"):
            if meta.get(ignored):
                item.warnings.append(
                    f"{ignored} was ignored: imported paths are drafts; publish in the editor."
                )
        title = str(meta.get("title") or "").strip()
        if not title:
            item.errors.append("title is required.")
        slug = str(meta.get("slug") or paths.unique_slug(title or "learning-path"))
        if problem := self.check_slug(slug):
            item.errors.append(f"Slug: {problem} Choose another address below.")
        images: dict[str, int] = {}

        def image(ref: Any, label: str) -> int | None:
            if not ref:
                return None
            ref = str(ref).strip()
            if ref.startswith("media:"):
                raw = ref[6:]
                asset = db.session.get(MediaAsset, int(raw)) if raw.isdigit() else None
                if asset is None or asset.status != "active" or asset.visibility != "public":
                    item.errors.append(f"{label}: {ref} is not an active public image.")
                    return None
                return asset.id
            if package.format != "zip":
                item.errors.append(f"{label}: package images need a ZIP (or use media:<id>).")
                return None
            try:
                found = package.resolve(ref, source)
            except ValidationError as exc:
                item.errors.append(f"{label}: {exc.message}")
                return None
            if found not in package.files or not found.lower().endswith(IMAGE_TYPES):
                item.errors.append(f'{label}: "{ref}" is not an image in the package.')
                return None
            if len(package.files[found]) > MAX_IMAGE_BYTES:
                item.errors.append(f'{label}: "{ref}" is larger than 10 MB.')
                return None
            return images.setdefault(found, TEMP + len(images) + 1)

        def resolve(ref, alt, caption, line):
            return image(ref, f"Line {line}")

        conversion = md.to_blocks(body_md, resolve)
        item.errors += conversion.errors
        item.warnings += conversion.warnings
        data: dict[str, Any] = {"title": title, "slug": slug, "description": conversion.blocks}
        for field in FIELDS:
            if field in meta and meta[field] is not None:
                data[field] = (
                    meta[field] if isinstance(meta[field], (list, int)) else str(meta[field])
                )
        for field in ("objectives", "skills", "audience"):
            if field in data:
                data[field] = [str(v) for v in as_list(data[field])]
        if meta.get("stages") is not None:
            data["stages"] = as_list(meta["stages"])
        cover = image(meta.get("cover"), "cover")
        thumb = image(meta.get("thumbnail"), "thumbnail")

        programmes, seen, report = [], set(), []
        for n, entry in enumerate(as_list(meta.get("programmes"))):
            where = f"Programme {n + 1}"
            entry = {"course": entry} if isinstance(entry, str) else entry
            if not isinstance(entry, dict) or not entry.get("course"):
                item.errors.append(
                    f"{where}: write programmes as {{course: <slug>, required: true}}."
                )
                continue
            ref = str(entry["course"]).strip()
            if ref.startswith("id:"):
                course = db.session.scalar(select(Course).where(Course.public_id == ref[3:]))
            else:
                course = db.session.scalar(select(Course).where(Course.slug == ref))
            if course is None:
                item.errors.append(
                    f'{where}: no programme "{ref}" exists. Imports never create programmes; '
                    "create or import it first."
                )
                continue
            if course.id in seen:
                item.errors.append(f'{where}: "{course.title}" is listed twice.')
                continue
            seen.add(course.id)
            required = entry.get("required", True)
            if not isinstance(required, bool):
                item.errors.append(f"{where}: required must be true or false.")
                required = True
            for w in paths.course_warnings(course):
                item.warnings.append(f"“{course.title}”: {w}.")
            programmes.append(
                {
                    "course_id": course.id,
                    "stage_key": entry.get("stage") or None,
                    "required": required,
                    "note": str(entry.get("note") or ""),
                }
            )
            report.append(
                {
                    "slug": course.slug,
                    "title": course.title,
                    "status": course.status,
                    "format": course.format,
                    "required": required,
                    "stage": entry.get("stage") or None,
                }
            )
        if not programmes and not item.errors:
            item.warnings.append(
                "No programmes yet: add them in the curriculum builder before publishing."
            )
        data["items"] = programmes
        # Dry run through the real service (rolled back), so every rule applies.
        if not [e for e in item.errors if not e.startswith("Slug")]:
            check = {k: v for k, v in data.items() if k != "description"}
            check["description"] = [
                b
                for b in data["description"]
                if not (b.get("type") == "image" and b["media_id"] >= TEMP)
            ]
            check["slug"] = paths.unique_slug(f"import-check-{slug}")  # slug checked above
            nested = db.session.begin_nested()
            try:
                paths.create(check, actor)
            except ValidationError as exc:
                item.errors += [f"Content: {m}" for m in _flatten(exc.details) or [exc.message]]
            finally:
                nested.rollback()
        item.title, item.slug = title, slug
        item.summary = {
            "programmes": report,
            "stages": [
                s.get("title") if isinstance(s, dict) else s for s in data.get("stages", [])
            ],
            "required": sum(1 for p in programmes if p["required"]),
            "optional": sum(1 for p in programmes if not p["required"]),
            "images": len(images),
            "status": "draft",
            "access": "unchanged (no enrolments, no purchases)",
        }
        item.data = {"payload": data, "images": images, "cover": cover, "thumbnail": thumb}
        return parsed

    def commit(self, package, parsed, actor, written) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for item in parsed.items:
            payload = dict(item.data["payload"])
            payload["slug"] = item.slug
            mapping: dict[int, int] = {}
            for path, temp in item.data["images"].items():
                asset, created = media_admin.upload(
                    package.files[path], posixpath.basename(path), {}, actor, written
                )
                mapping[temp] = asset.id
                if created:
                    records.append({"type": "media", "id": asset.id, "path": path})
            payload["description"] = [
                {**b, "media_id": mapping.get(b["media_id"], b["media_id"])}
                if b.get("type") == "image"
                else b
                for b in payload["description"]
            ]
            for key in ("cover", "thumbnail"):
                ref = item.data[key]
                if ref:
                    payload[f"{key}_media_id" if key == "thumbnail" else "cover_media_id"] = (
                        mapping.get(ref, ref)
                    )
            path = paths.create(payload, actor)
            records.append(
                {
                    "type": "learning_path",
                    "id": path.id,
                    "slug": path.slug,
                    "title": path.title,
                    "stamp": path.lock_version,
                }
            )
        return records

    def undo_problem(self, record: dict[str, Any]) -> str | None:
        if record["type"] == "media":
            return None
        path = db.session.get(LearningPath, record["id"])
        if path is None:
            return None
        if path.status != "draft" or path.first_published_at is not None:
            return "it has been published or scheduled"
        if path.lock_version != record.get("stamp"):
            return "it has been edited since the import"
        if db.session.scalar(
            select(LearningPathEnrollment.id).where(LearningPathEnrollment.path_id == path.id)
        ):
            return "learners have started it"
        return None

    def undo(self, record: dict[str, Any], actor: User):
        if record["type"] == "learning_path":
            path = db.session.get(LearningPath, record["id"])
            if path is not None:
                audit_service.record(
                    "learning_path.deleted",
                    "learning_path",
                    path.id,
                    actor=actor,
                    details={"reason": "import undone"},
                )
                db.session.delete(path)
                db.session.flush()
            return []
        asset = db.session.get(MediaAsset, record["id"])
        if asset is None or media_admin.usages_for(asset):
            return []
        return media_admin.delete(asset, actor)


def export_markdown(path: LearningPath) -> str:
    """``tpa.learning-path/1`` Markdown; images as ``media:<id>`` (re-importable here)."""
    data: dict[str, Any] = {"schema": SCHEMA, "title": path.title, "slug": path.slug}
    for field in FIELDS:
        value = getattr(path, field)
        if value not in (None, "", []):
            data[field] = value
    if path.stages:
        data["stages"] = path.stages
    if path.cover_media_id:
        data["cover"] = f"media:{path.cover_media_id}"
    if path.thumbnail_media_id:
        data["thumbnail"] = f"media:{path.thumbnail_media_id}"
    data["programmes"] = [
        {
            "course": i.course.slug,
            **({"stage": i.stage_key} if i.stage_key else {}),
            "required": i.required,
            **({"note": i.note} if i.note else {}),
        }
        for i in path.items
    ]
    front = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=1000).strip()
    return f"---\n{front}\n---\n\n{md.from_blocks(path.description or [])}\n"


register(LearningPathImporter())
