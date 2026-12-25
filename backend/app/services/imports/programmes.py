"""Learning programme imports (``tpa.programme/1``) and exports.

A whole programme in one package: the course (or masterclass, workshop, series, challenge,
guided programme), its modules, lessons and assessments. Accepted input:

- a ZIP with ``programme.yaml`` plus module folders (``module.yaml`` + lesson ``.md`` files),
  assessment YAML files and images;
- a single ``.yaml`` / ``.json`` file with everything inline (lesson text in ``content``).

Everything is created through the existing course services (``courses.admin.create``,
``curriculum.save_module`` / ``save_lesson``, ``assessments.save_assessment`` /
``save_question``) so the same validation, permissions and audit trail apply as in the
course editor. The preview runs those services inside a savepoint and rolls it back, so
what the preview reports is exactly what the commit will do.

Imports never: publish a course or lesson, open enrolment to anyone, enrol a learner, grant
paid access, set prices, issue certificates, or touch existing courses.
"""

from __future__ import annotations

import hashlib
import json
import posixpath
from typing import Any

from sqlalchemy import func, select

from ...auth.permissions import Permission as P
from ...extensions import db
from ...models import (
    Assessment,
    Author,
    Course,
    CourseCategory,
    CourseEnrollment,
    MediaAsset,
    Product,
    User,
)
from ...models.courses import COURSE_FORMATS
from ...utils.errors import APIError, ValidationError
from ...utils.validation import SLUG_RE, slugify
from .. import audit_service
from ..admin import media_admin
from ..courses import admin as course_admin
from ..courses import assessments as course_assessments
from ..courses import curriculum
from . import markdown as md
from .engine import Item, Parsed, register
from .package import (
    MAX_IMAGE_BYTES,
    Package,
    as_list,
    as_text,
    load_json,
    load_yaml,
    split_front_matter,
)

SCHEMA = "tpa.programme/1"
MAX_MODULES = 60
MAX_LESSONS = 400
MAX_ASSESSMENTS = 60
MAX_QUESTIONS = 200
IMAGE_TYPES = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif")
FORMAT_ALIASES = {
    "guided_reflection": "guided_programme",
    "guided": "guided_programme",
    "guided_program": "guided_programme",
    "learning_series": "series",
}
OPTION_IDS = "abcdefghij"


class _Problems(Exception):
    """Raised in dry runs to stop after collecting problems (rolled back by the caller)."""


def _flatten(prefix: str, exc: APIError) -> list[str]:
    details = exc.details
    out: list[str] = []
    if isinstance(details, dict):
        for key, value in details.items():
            label = "" if key in ("_unknown", "body") else f"{key}: "
            for message in value if isinstance(value, list) else [value]:
                if isinstance(message, dict):
                    for index, problems in message.items():
                        where = f"block {int(index) + 1}: " if str(index).isdigit() else ""
                        for problem in problems if isinstance(problems, list) else [problems]:
                            out.append(f"{prefix}{label}{where}{problem}")
                    continue
                out.append(f"{prefix}{label}{message}")
    if not out:
        out.append(f"{prefix}{exc.message}")
    return out


def _lookup(model, value: Any):
    value = str(value or "").strip()
    if not value:
        return None
    name = Author.display_name if model is Author else model.name
    return db.session.scalar(select(model).where(model.slug == value)) or db.session.scalar(
        select(model).where(func.lower(name) == value.lower())
    )


def _int_or_none(value: Any, label: str, errors: list[str]) -> int | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        try:
            return int(str(value).strip())
        except ValueError:
            errors.append(f"{label} must be a whole number.")
            return None
    return value


class _Context:
    """Reads one programme package into service payloads, collecting problems."""

    def __init__(self, package: Package, item: Item, actor: User):
        self.package, self.item, self.actor = package, item, actor
        self.images: dict[str, int] = {}  # package path -> temporary id
        self.image_meta: dict[int, dict[str, str]] = {}

    def error(self, message: str) -> None:
        self.item.errors.append(message)

    def warn(self, message: str) -> None:
        self.item.warnings.append(message)

    # images --------------------------------------------------------------------------

    def image(self, ref: str, alt: str, caption: str, where: Any, base: str = "") -> int | None:
        ref = (ref or "").strip()
        if ref.startswith("media:"):
            raw = ref[6:]
            asset = db.session.get(MediaAsset, int(raw)) if raw.isdigit() else None
            if (
                asset is None
                or asset.visibility != "public"
                or asset.status != "active"
                or not asset.mime_type.startswith("image/")
            ):
                self.error(f"{where}: {ref} is not an active public image.")
                return None
            return asset.id
        if ref.startswith(("http://", "https://", "//", "data:")):
            self.error(f"{where}: images must be in the package or the media library (media:123).")
            return None
        try:
            path = self.package.resolve(ref, base)
        except ValidationError as exc:
            self.error(f"{where}: {exc.message}")
            return None
        if path not in self.package.files:
            self.error(f'{where}: the image "{ref}" is not in the package.')
            return None
        if not path.lower().endswith(IMAGE_TYPES):
            self.error(f'{where}: "{ref}" is not a supported image type.')
            return None
        if len(self.package.files[path]) > MAX_IMAGE_BYTES:
            self.error(f'{where}: "{ref}" is larger than 10 MB.')
            return None
        temp = self.images.setdefault(path, 2_000_000_000 + len(self.images) + 1)
        self.image_meta.setdefault(temp, {"path": path, "alt": alt, "caption": caption})
        return temp

    def markdown(self, text: str, where: str, base: str) -> list[dict[str, Any]]:
        def resolve(ref, alt, caption, line):
            return self.image(ref, alt, caption, f"{where}, line {line}", base)

        conversion = md.to_blocks(text or "", resolve, lesson=True)
        for message in conversion.errors:
            self.error(f"{where}: {message}")
        for message in conversion.warnings:
            self.warn(f"{where}: {message}")
        blocks = conversion.blocks
        if conversion.h1:
            blocks.insert(0, {"type": "heading", "level": 2, "text": conversion.h1})
        return blocks

    # documents -----------------------------------------------------------------------

    def doc(self, path: str, base: str = "") -> tuple[dict[str, Any], str]:
        """(fields, Markdown body) of a YAML, JSON or Markdown file in the package."""
        clean = self.package.resolve(path, base)
        text = self.package.text(clean)
        if clean.endswith((".yaml", ".yml")):
            return load_yaml(text, clean), ""
        if clean.endswith(".json"):
            value = load_json(text, clean)
            if not isinstance(value, dict):
                raise ValidationError(f"{clean} must be a JSON object.")
            return value, ""
        return split_front_matter(text)


def _root_document(package: Package) -> tuple[str, dict[str, Any]]:
    if package.format == "zip":
        for name in ("programme.yaml", "programme.yml", "programme.json", "course.yaml"):
            if name in package.files:
                text = package.text(name)
                data = load_json(text, name) if name.endswith(".json") else load_yaml(text, name)
                if not isinstance(data, dict):
                    raise ValidationError(f"{name} must be a mapping.")
                return name, data
        raise ValidationError("The package needs a programme.yaml at its top level.")
    name = next(iter(package.files))
    text = package.text(name)
    if package.format == "json":
        data = load_json(text, name)
    elif package.format in ("yaml", "markdown"):
        if package.format == "markdown" and text.lstrip().startswith("---"):
            data, _ = split_front_matter(text)
        else:
            data = load_yaml(text, name)
    else:
        raise ValidationError("Upload programme.yaml, a programme JSON file or a ZIP package.")
    if not isinstance(data, dict):
        raise ValidationError(f"{name} must be a mapping.")
    return name, data


class ProgrammeImporter:
    kind = "programme"
    label = "Learning programmes"
    required_permissions = (
        P.COURSES_CREATE.value,
        P.COURSES_MANAGE_CURRICULUM.value,
        P.COURSES_MANAGE_ASSESSMENTS.value,
    )
    undo_any_permission = P.COURSES_ARCHIVE.value
    templates = [
        {"name": "programme-example.yaml", "label": "Programme in one file (YAML)"},
        {"name": "programme-package.zip", "label": "Programme package (ZIP)"},
    ]

    def check_slug(self, slug: str) -> str | None:
        if slug in course_admin.RESERVED_SLUGS:
            return f'"{slug}" is used by the site.'
        if db.session.scalar(select(Course.id).where(Course.slug == slug)):
            return f'"{slug}" is already used by another course.'
        return None

    # ---- parse (dry run) ------------------------------------------------------------

    def parse(self, package: Package, actor: User) -> Parsed:
        parsed = Parsed()
        item = Item(index=0, type="programme")
        parsed.items.append(item)
        try:
            source, root = _root_document(package)
        except ValidationError as exc:
            item.errors.append(exc.message)
            return parsed
        item.source = source
        ctx = _Context(package, item, actor)
        plan = self._plan(ctx, root, source)
        item.title, item.slug = plan["course"].get("title", ""), plan["course"].get("slug", "")
        if item.slug and SLUG_RE.match(item.slug) and (problem := self.check_slug(item.slug)):
            item.errors.append(f"Slug: {problem}")
        item.data = {"plan": plan, "ctx": ctx}
        # Run the real services in a savepoint: exact validation, nothing kept.
        if not item.errors:
            savepoint = db.session.begin_nested()
            try:
                self._build(plan, ctx, actor, dry_run=True)
            except _Problems:
                pass
            except APIError as exc:
                item.errors += _flatten("", exc)
            finally:
                savepoint.rollback()
        item.summary = self._summary(plan, ctx)
        return parsed

    def _plan(self, ctx: _Context, root: dict[str, Any], source: str) -> dict[str, Any]:
        """Normalise the package into service payloads (no database writes)."""
        errors: list[str] = []
        if root.get("schema") not in (None, SCHEMA):
            errors.append(f"schema must be {SCHEMA}.")
        if root.get("mode", "create") != "create":
            errors.append("Only mode: create is supported; edit existing courses in the CMS.")
        for ignored in ("status", "published_at"):
            if root.get(ignored) not in (None, "", "draft"):
                ctx.warn(f"{ignored} was ignored: imports always create drafts.")
        fmt = str(root.get("format") or root.get("type") or "course").strip().lower()
        fmt = FORMAT_ALIASES.get(fmt, fmt)
        if fmt == "learning_path":
            errors.append(
                "Learning paths (a sequence of courses) are not available yet; import each "
                "course separately."
            )
        elif fmt not in COURSE_FORMATS:
            errors.append(f"format must be one of: {', '.join(COURSE_FORMATS)}.")
            fmt = "course"
        title = ""
        try:
            title = as_text(root.get("title"), 200)
        except ValidationError as exc:
            errors.append(f"title: {exc.message}")
        if not title:
            errors.append("title is required.")
        slug = str(root.get("slug") or "").strip() or slugify(title)[:200].strip("-")
        if slug and not root.get("slug"):
            ctx.warn(f'No slug given; using "{slug}".')
        if slug and not SLUG_RE.match(slug):
            errors.append("Slug: use lowercase letters, numbers and hyphens.")
        course: dict[str, Any] = {"title": title, "slug": slug, "format": fmt}
        for key, field, limit in (
            ("subtitle", "subtitle", 240),
            ("summary", "summary", 400),
            ("short_description", "summary", 400),
        ):
            if root.get(key) and field not in course:
                try:
                    course[field] = as_text(root[key], limit)
                except ValidationError as exc:
                    errors.append(f"{key}: {exc.message}")
        description = root.get("description")
        if root.get("description_file"):
            try:
                _, body = ctx.doc(str(root["description_file"]), source)
                description = body or ctx.package.text(
                    ctx.package.resolve(str(root["description_file"]), source)
                )
            except ValidationError as exc:
                errors.append(f"description_file: {exc.message}")
        if description:
            conversion = md.to_blocks(str(description))
            course["description"] = conversion.blocks
            errors += [f"Description: {m}" for m in conversion.errors]
        outcomes = [str(x) for x in as_list(root.get("outcomes") or root.get("objectives"))]
        skills = [str(x) for x in as_list(root.get("skills"))]
        if outcomes or skills:
            course["outcomes"] = outcomes + [s for s in skills if s not in outcomes]
        for key in ("prerequisites", "audience"):
            value = (
                root.get(key)
                if key != "audience"
                else root.get("audience") or root.get("target_audience")
            )
            if value:
                course[key] = [str(x) for x in as_list(value)]
        level = root.get("level") or root.get("difficulty")
        if level:
            course["level"] = str(level).strip().lower().replace(" ", "_")
        minutes = _int_or_none(
            root.get("estimated_minutes") or root.get("duration_minutes"), "duration", errors
        )
        if minutes is not None:
            course["estimated_minutes"] = minutes
        author = root.get("author") or root.get("instructor")
        if author:
            found = _lookup(Author, author)
            if found is None or found.status != "active":
                ctx.warn(f'Instructor "{author}" was not found; left empty.')
            else:
                course["author_id"] = found.id
        if root.get("category"):
            category = _lookup(CourseCategory, root["category"])
            if category is None:
                ctx.warn(f'Category "{root["category"]}" was not found; left empty.')
            else:
                course["category_id"] = category.id
        if as_list(root.get("tags")):
            ctx.warn("tags are not used by courses; use topics or a category.")
        cover = root.get("cover_image")
        if cover:
            cover = {"file": cover} if isinstance(cover, str) else cover
            ref = cover.get("file") or (
                f"media:{cover['media_id']}" if cover.get("media_id") else ""
            )
            media_id = ctx.image(ref, "", "", "cover_image", source) if ref else None
            if media_id:
                course["cover_media_id"] = media_id
                if media_id >= 2_000_000_000:
                    ctx.image_meta[media_id]["alt"] = str(cover.get("alt") or "")[:300]
                    if not cover.get("alt"):
                        ctx.warn("The cover image has no alt text.")
        access = root.get("access") if isinstance(root.get("access"), dict) else {}
        access_type = str(access.get("type") or "free")
        if access_type not in ("free", "premium"):
            errors.append("access.type must be free or premium.")
        course["access_type"] = access_type if access_type in ("free", "premium") else "free"
        if access_type == "premium":
            product_ref = access.get("product")
            product = (
                db.session.scalar(select(Product).where(Product.slug == str(product_ref)))
                if product_ref
                else None
            )
            if product is None:
                errors.append(
                    "Premium programmes need access.product: the slug of an existing product "
                    "(import or create the product first; prices are never set by imports)."
                )
            else:
                course["product_id"] = product.id
                ctx.warn(
                    f'Linked to the product "{product.title}". Buyers of that product get access '
                    "once you publish the course."
                )
        if access.get("access_days") not in (None, ""):
            course["access_days"] = _int_or_none(access.get("access_days"), "access_days", errors)
        if "enrollment_open" in access:
            course["enrollment_open"] = bool(access["enrollment_open"])
        completion = root.get("completion") if isinstance(root.get("completion"), dict) else {}
        if "certificate" in completion:
            course["certificate_enabled"] = bool(completion["certificate"])
        seo = root.get("seo") if isinstance(root.get("seo"), dict) else {}
        for key, field, limit in (
            ("title", "seo_title", 200),
            ("meta_description", "meta_description", 320),
        ):
            if seo.get(key):
                try:
                    course[field] = as_text(seo[key], limit)
                except ValidationError as exc:
                    errors.append(f"seo.{key}: {exc.message}")
        if as_list(root.get("resources")):
            ctx.warn(
                "resources were not imported: downloadable worksheets belong to the course's "
                "product (import the product package, then use ::: download with its file_id)."
            )

        modules = self._modules(ctx, root, source, errors)
        assessments = self._assessments(ctx, root.get("assessments"), source, None, errors)
        for module in modules:
            assessments += module.pop("assessments")
        if len(assessments) > MAX_ASSESSMENTS:
            errors.append(f"A programme can have at most {MAX_ASSESSMENTS} assessments.")
        for message in errors:
            ctx.error(message)
        return {"course": course, "modules": modules, "assessments": assessments}

    def _modules(self, ctx, root, source, errors) -> list[dict[str, Any]]:
        modules = []
        entries = as_list(root.get("modules"))
        if not entries:
            errors.append("A programme needs at least one module.")
        if len(entries) > MAX_MODULES:
            errors.append(f"A programme can have at most {MAX_MODULES} modules.")
        lesson_total = 0
        for m_index, entry in enumerate(entries[:MAX_MODULES]):
            where = f"Module {m_index + 1}"
            base = source
            data: dict[str, Any] = {}
            if isinstance(entry, dict) and (entry.get("folder") or entry.get("file")):
                ref = entry.get("file") or posixpath.join(str(entry["folder"]), "module.yaml")
                try:
                    data, _ = ctx.doc(str(ref), source)
                    base = ctx.package.resolve(str(ref), source)
                except ValidationError as exc:
                    errors.append(f"{where}: {exc.message}")
                    continue
                data = {**data, **{k: v for k, v in entry.items() if k not in ("folder", "file")}}
            elif isinstance(entry, dict):
                data = entry
            else:
                errors.append(f"{where}: write each module as a mapping (title, lessons…).")
                continue
            module = {
                "data": {
                    "title": str(data.get("title") or "").strip(),
                    "description": str(data.get("description") or "").strip(),
                    "objectives": [str(x) for x in as_list(data.get("objectives"))],
                },
                "lessons": [],
                "where": where,
            }
            if not module["data"]["title"]:
                errors.append(f"{where}: title is required.")
            lessons = as_list(data.get("lessons"))
            if not lessons:
                ctx.warn(f"{where} has no lessons.")
            for l_index, lesson_entry in enumerate(lessons):
                lesson_total += 1
                if lesson_total > MAX_LESSONS:
                    errors.append(f"A programme can have at most {MAX_LESSONS} lessons.")
                    break
                lesson = self._lesson(ctx, lesson_entry, base, f"{where}, lesson {l_index + 1}")
                if lesson:
                    module["lessons"].append(lesson)
            last_slug = module["lessons"][-1]["data"].get("slug") if module["lessons"] else None
            module["assessments"] = self._assessments(
                ctx, data.get("assessments"), base, last_slug, errors, prefix=where
            )
            modules.append(module)
        return modules

    def _lesson(self, ctx, entry, base, where) -> dict[str, Any] | None:
        body_md = ""
        if isinstance(entry, str):
            entry = {"file": entry}
        if not isinstance(entry, dict):
            ctx.error(f"{where}: write each lesson as a file path or a mapping.")
            return None
        fields = dict(entry)
        lesson_base = base
        if entry.get("file"):
            try:
                doc, body_md = ctx.doc(str(entry["file"]), base)
                lesson_base = ctx.package.resolve(str(entry["file"]), base)
            except ValidationError as exc:
                ctx.error(f"{where}: {exc.message}")
                return None
            fields = {**doc, **{k: v for k, v in entry.items() if k != "file"}}
        body_md = fields.get("content") or fields.get("body_markdown") or body_md
        title = str(fields.get("title") or "").strip()
        where = f"{where} ({title})" if title else where
        data: dict[str, Any] = {"title": title}
        slug = str(fields.get("slug") or "").strip()
        if slug:
            data["slug"] = slug
        if fields.get("summary") or fields.get("description"):
            data["summary"] = str(fields.get("summary") or fields.get("description")).strip()
        errors: list[str] = []
        minutes = _int_or_none(
            fields.get("estimated_minutes"), f"{where}: estimated_minutes", errors
        )
        if minutes is not None:
            data["estimated_minutes"] = minutes
        for flag in ("is_preview", "completion_required"):
            if flag in fields:
                data[flag] = bool(fields[flag])
        blocks = ctx.markdown(str(body_md or ""), where, lesson_base)
        for key, kind in (("video", "video"), ("video_url", "video")):
            if fields.get(key):
                parsed = md.parse_video_url(str(fields[key]))
                if parsed is None:
                    errors.append(f"{where}: only YouTube and Vimeo video links are supported.")
                else:
                    blocks.insert(
                        0,
                        {
                            "type": kind,
                            "provider": parsed[0],
                            "video_id": parsed[1],
                            "title": title or "Video",
                        },
                    )
        if fields.get("audio_url"):
            url = str(fields["audio_url"]).strip()
            if url.startswith("https://"):
                blocks.insert(
                    0,
                    {
                        "type": "callout",
                        "tone": "info",
                        "title": "Listen",
                        "text": f"[Play the audio for this lesson]({url})",
                    },
                )
                ctx.warn(f"{where}: audio is shown as a link (audio uploads are not enabled yet).")
            else:
                errors.append(f"{where}: audio_url must be an https:// address.")
        for reflection in as_list(fields.get("reflection_questions")):
            blocks.append(
                {
                    "type": "exercise",
                    "id": md._exercise_id(str(reflection), md.Conversion(blocks=blocks)),
                    "title": "Reflect",
                    "prompt": str(reflection),
                    "required": False,
                    "allow_response": True,
                }
            )
        if not blocks:
            errors.append(f"{where}: the lesson has no content.")
        if not title:
            errors.append(f"{where}: title is required.")
        data["body"] = blocks
        for message in errors:
            ctx.error(message)
        return {"data": data, "where": where}

    def _assessments(self, ctx, entries, base, default_lesson, errors, prefix="") -> list[dict]:
        out = []
        for a_index, entry in enumerate(as_list(entries)):
            where = f"{prefix + ', ' if prefix else ''}assessment {a_index + 1}"
            if isinstance(entry, str):
                entry = {"file": entry}
            if not isinstance(entry, dict):
                errors.append(f"{where}: write each assessment as a file path or a mapping.")
                continue
            data = dict(entry)
            if entry.get("file"):
                try:
                    doc, _ = ctx.doc(str(entry["file"]), base)
                except ValidationError as exc:
                    errors.append(f"{where}: {exc.message}")
                    continue
                data = {**doc, **{k: v for k, v in entry.items() if k != "file"}}
            title = str(data.get("title") or "").strip()
            where = f"{where} ({title})" if title else where
            payload: dict[str, Any] = {"title": title}
            for key in ("kind", "description", "show_answers"):
                if data.get(key) not in (None, ""):
                    payload[key] = data[key]
            for key in ("passing_score", "max_attempts", "time_limit_minutes"):
                if data.get(key) not in (None, ""):
                    payload[key] = data[key]
            for key in (
                "required_for_completion",
                "practice",
                "shuffle_questions",
                "shuffle_options",
            ):
                if key in data:
                    payload[key] = bool(data[key])
            questions = []
            raw_questions = as_list(data.get("questions"))
            if len(raw_questions) > MAX_QUESTIONS:
                errors.append(f"{where}: at most {MAX_QUESTIONS} questions.")
            for q_index, question in enumerate(raw_questions[:MAX_QUESTIONS]):
                q = self._question(question, f"{where}, question {q_index + 1}", errors)
                if q:
                    questions.append(q)
            if not questions:
                errors.append(f"{where}: add at least one question.")
            out.append(
                {
                    "data": payload,
                    "questions": questions,
                    "after_lesson": data.get("after_lesson")
                    or data.get("lesson")
                    or default_lesson,
                    "where": where,
                }
            )
        return out

    def _question(self, question, where, errors) -> dict[str, Any] | None:
        if not isinstance(question, dict):
            errors.append(f"{where}: write the question as a mapping (kind, prompt, options…).")
            return None
        kind = str(question.get("kind") or "single_choice")
        data: dict[str, Any] = {"kind": kind, "prompt": question.get("prompt")}
        for key in ("explanation", "help_text", "points", "required", "settings"):
            if key in question:
                data[key] = question[key]
        if kind in ("single_choice", "multiple_select"):
            options = as_list(question.get("options"))
            norm = []
            for i, option in enumerate(options[:10]):
                if isinstance(option, dict):
                    norm.append(
                        {"id": str(option.get("id") or OPTION_IDS[i]), "text": option.get("text")}
                    )
                else:
                    norm.append({"id": OPTION_IDS[i], "text": str(option)})
            data["options"] = norm
            correct = question.get("correct", question.get("answer"))
            correct = correct if isinstance(correct, list) else [correct]
            ids = []
            for value in correct:
                if (
                    isinstance(value, int)
                    and not isinstance(value, bool)
                    and 0 <= value < len(norm)
                ):
                    ids.append(norm[value]["id"])
                elif isinstance(value, str):
                    match = next((o["id"] for o in norm if value in (o["id"], o["text"])), None)
                    if match:
                        ids.append(match)
                    else:
                        errors.append(f'{where}: the correct answer "{value}" is not an option.')
            data["correct"] = ids
        elif kind == "true_false":
            value = question.get("correct", question.get("answer"))
            value = value[0] if isinstance(value, list) and value else value
            data["correct"] = [bool(value)] if isinstance(value, bool) else [str(value).lower()]
        return {"data": data, "where": where}

    def _summary(self, plan, ctx) -> dict[str, Any]:
        course = plan["course"]
        return {
            "format": course.get("format"),
            "access_type": course.get("access_type", "free"),
            "level": course.get("level", "all_levels"),
            "modules": [
                {
                    "title": m["data"]["title"],
                    "lessons": [lesson["data"]["title"] for lesson in m["lessons"]],
                }
                for m in plan["modules"]
            ],
            "lesson_count": sum(len(m["lessons"]) for m in plan["modules"]),
            "assessments": [
                {
                    "title": a["data"]["title"],
                    "kind": a["data"].get("kind", "quiz"),
                    "questions": len(a["questions"]),
                }
                for a in plan["assessments"]
            ],
            "images": len(ctx.images),
            "status": "draft",
            "certificate_enabled": course.get("certificate_enabled", True),
        }

    # ---- build (dry run or real) ----------------------------------------------------

    def _build(self, plan, ctx, actor, *, dry_run: bool, written=None, records=None):
        """Create everything through the course services. In a dry run, problems are
        collected per section and images keep temporary ids (never uploaded)."""
        problems = ctx.item.errors

        def attempt(where, fn, *args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except APIError as exc:
                if not dry_run:
                    raise
                problems.extend(_flatten(f"{where}: " if where else "", exc))
                return None

        mapping: dict[int, int] = {}
        if not dry_run:
            for path, temp in ctx.images.items():
                meta = ctx.image_meta[temp]
                asset, created = media_admin.upload(
                    ctx.package.files[path],
                    posixpath.basename(path),
                    {
                        k: v
                        for k, v in (
                            ("alt_text", meta.get("alt", "")),
                            ("caption", meta.get("caption", "")),
                        )
                        if v
                    },
                    actor,
                    written,
                )
                mapping[temp] = asset.id
                if created:
                    records.append({"type": "media", "id": asset.id, "path": path})

        def remap(value):
            from .articles import _remap

            return _remap(value, mapping) if mapping else value

        course_data = dict(plan["course"])
        if course_data.get("cover_media_id", 0) >= 2_000_000_000:
            if dry_run:
                course_data.pop("cover_media_id")
            else:
                course_data["cover_media_id"] = mapping[course_data["cover_media_id"]]
        course = attempt("Programme", course_admin.create, course_data, actor)
        if course is None:
            raise _Problems()
        lessons_by_slug: dict[str, Any] = {}
        for module_plan in plan["modules"]:
            module = attempt(
                module_plan["where"], curriculum.save_module, course, module_plan["data"], actor
            )
            if module is None:
                continue
            for lesson_plan in module_plan["lessons"]:
                data = dict(lesson_plan["data"])
                data["body"] = remap(data["body"])
                if dry_run:
                    data["body"] = [
                        b
                        for b in data["body"]
                        if not (b.get("type") == "image" and b.get("media_id", 0) >= 2_000_000_000)
                    ]
                lesson = attempt(
                    lesson_plan["where"], curriculum.save_lesson, course, data, actor, module=module
                )
                if lesson is not None:
                    lessons_by_slug[lesson.slug] = lesson
        for assessment_plan in plan["assessments"]:
            data = dict(assessment_plan["data"])
            target = assessment_plan.get("after_lesson")
            if target:
                lesson = lessons_by_slug.get(str(target))
                if lesson is None:
                    message = f'{assessment_plan["where"]}: lesson "{target}" was not found.'
                    if not dry_run:
                        raise ValidationError(message)
                    problems.append(message)
                else:
                    data["lesson_id"] = lesson.id
            assessment = attempt(
                assessment_plan["where"], course_assessments.save_assessment, course, data, actor
            )
            if assessment is None:
                continue
            for question in assessment_plan["questions"]:
                attempt(
                    question["where"],
                    course_assessments.save_question,
                    assessment,
                    question["data"],
                    actor,
                )
        db.session.flush()
        if dry_run:
            raise _Problems()
        return course

    # ---- commit / undo --------------------------------------------------------------

    def commit(self, package, parsed, actor, written) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for item in parsed.items:
            plan, ctx = item.data["plan"], item.data["ctx"]
            plan["course"]["slug"] = item.slug or plan["course"]["slug"]
            course = self._build(plan, ctx, actor, dry_run=False, written=written, records=records)
            records.append(
                {
                    "type": "course",
                    "id": course.id,
                    "slug": course.slug,
                    "title": course.title,
                    "stamp": fingerprint(course),
                }
            )
        return records

    def undo_problem(self, record: dict[str, Any]) -> str | None:
        if record["type"] == "media":
            return None
        course = db.session.get(Course, record["id"])
        if course is None:
            return None
        if course.status != "draft" or course.first_published_at:
            return "it has been published or scheduled"
        if db.session.scalar(
            select(func.count(CourseEnrollment.id)).where(CourseEnrollment.course_id == course.id)
        ):
            return "it has learners"
        if fingerprint(course) != record.get("stamp"):
            return "it has been edited since the import"
        return None

    def undo(self, record: dict[str, Any], actor: User) -> list[tuple[str, bool]]:
        if record["type"] == "course":
            course = db.session.get(Course, record["id"])
            if course is not None:
                audit_service.record(
                    "course.deleted",
                    "course",
                    course.id,
                    actor=actor,
                    details={"title": course.title, "reason": "import undone"},
                )
                db.session.delete(course)
                db.session.flush()
            return []
        asset = db.session.get(MediaAsset, record["id"])
        if asset is None or media_admin.usages_for(asset):
            return []
        return media_admin.delete(asset, actor)


def fingerprint(course: Course) -> str:
    """A stamp of the course and everything in it: changes when anyone edits any part."""
    parts = [course.lock_version, course.title, course.status]
    for module in course.modules:
        parts += [module.id, module.title, module.position]
        for lesson in module.lessons:
            parts += [lesson.id, lesson.lock_version, lesson.status, lesson.position]
    for assessment in db.session.scalars(
        select(Assessment).where(Assessment.course_id == course.id).order_by(Assessment.id)
    ):
        parts += [assessment.id, assessment.status, len(assessment.questions)]
        parts += [q.updated_at.isoformat() if q.updated_at else "" for q in assessment.questions]
    return hashlib.sha256(json.dumps(parts, default=str).encode()).hexdigest()[:32]


register(ProgrammeImporter())
