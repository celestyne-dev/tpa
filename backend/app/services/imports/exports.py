"""Content exports that re-import cleanly: learning programmes and digital products as ZIP
packages (``tpa.programme/1`` / ``tpa.product/1``) and quote collections as CSV.

Exports carry content only. Never included: learners, enrolments, progress, certificates,
customers, orders, entitlements, prices, payment settings, audit logs, user accounts or
secrets. Images referenced by the content are packed as files (the original upload when it
is kept, else the largest optimised version) so a re-import recreates them; on the same site
identical files are de-duplicated by checksum. Protected product files are included only for
people who may manage them (``products.manage_files``); otherwise they are listed as omitted.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from typing import Any

import yaml
from sqlalchemy import select

from ...auth.permissions import Permission as P
from ...auth.rbac import effective_permissions
from ...extensions import db
from ...models import Assessment, Course, MediaAsset, Product, User
from ...storage import get_storage
from ...storage.private_files import get_private_storage
from ..courses import revisions as lesson_revisions
from . import markdown as md

_EXT = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/avif": ".avif",
}


def _yaml(data: dict[str, Any]) -> str:
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=1000)


class _Media:
    """Collects media referenced by exported content as package files."""

    def __init__(self, folder: str = "media"):
        self.folder = folder
        self.files: dict[str, bytes] = {}
        self.paths: dict[int, str] = {}
        self.missing: list[int] = []

    def path(self, media_id: int) -> str:
        if media_id in self.paths:
            return self.paths[media_id]
        asset = db.session.get(MediaAsset, media_id)
        data, ext = None, ".jpg"
        if asset is not None:
            try:
                if asset.original_key:
                    data = get_storage().read(asset.original_key, public=False)
                    ext = _EXT.get(asset.original_mime or "", ext)
                elif asset.is_managed and asset.current_variants():
                    best = max(asset.current_variants(), key=lambda v: v.width)
                    data = get_storage().read(best.storage_key, public=True)
                    ext = "." + best.format
            except OSError:
                data = None
        if data is None:
            # Not exportable (missing file or a built-in static image): keep the reference.
            self.missing.append(media_id)
            self.paths[media_id] = f"media:{media_id}"
            return self.paths[media_id]
        name = f"{self.folder}/{media_id}-{(asset.filename or 'image')[:60]}{ext}"
        self.files[name] = data
        self.paths[media_id] = name
        return name

    def relative(self, media_id: int, base_depth: int) -> str:
        path = self.path(media_id)
        return path if path.startswith("media:") else "../" * base_depth + path


def _zip(root: str, files: dict[str, bytes | str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(f"{root}/{name}", data)
    return buffer.getvalue()


# ---- programmes -------------------------------------------------------------------------


def _question(q) -> dict[str, Any]:
    out: dict[str, Any] = {"kind": q.kind, "prompt": q.prompt}
    if q.kind in ("single_choice", "multiple_select"):
        out["options"] = [o["text"] for o in q.options]
        ids = [o["id"] for o in q.options]
        out["correct"] = [ids.index(c) for c in q.correct if c in ids]
    elif q.kind == "true_false":
        out["correct"] = (q.correct or ["true"])[0] == "true"
    for key in ("explanation", "help_text"):
        if getattr(q, key):
            out[key] = getattr(q, key)
    if q.settings:
        out["settings"] = q.settings
    if q.points != 1:
        out["points"] = q.points
    if not q.required:
        out["required"] = False
    return out


def programme_export(course: Course) -> tuple[str, bytes]:
    media = _Media()
    files: dict[str, bytes | str] = {}
    root: dict[str, Any] = {
        "schema": "tpa.programme/1",
        "mode": "create",
        "format": course.format,
        "slug": course.slug,
        "title": course.title,
    }
    for key in ("subtitle", "summary"):
        if getattr(course, key):
            root[key] = getattr(course, key)
    if course.description:
        files["description.md"] = md.from_blocks(
            course.description, media_path=lambda i: media.path(i)
        )
        root["description_file"] = "description.md"
    root["level"] = course.level
    if course.estimated_minutes:
        root["estimated_minutes"] = course.estimated_minutes
    if course.author:
        root["instructor"] = course.author.slug
    if course.category:
        root["category"] = course.category.slug
    for key in ("outcomes", "prerequisites", "audience"):
        if getattr(course, key):
            root[key] = list(getattr(course, key))
    if course.cover_media_id:
        asset = db.session.get(MediaAsset, course.cover_media_id)
        root["cover_image"] = {"file": media.path(course.cover_media_id)}
        if asset is not None and asset.alt_text:
            root["cover_image"]["alt"] = asset.alt_text
        if root["cover_image"]["file"].startswith("media:"):
            root["cover_image"] = {"media_id": course.cover_media_id}
    access: dict[str, Any] = {"type": course.access_type, "enrollment_open": course.enrollment_open}
    if course.product is not None:
        access["product"] = course.product.slug
    if course.access_days:
        access["access_days"] = course.access_days
    root["access"] = access
    root["completion"] = {"certificate": course.certificate_enabled}
    seo = {
        k: v
        for k, v in (("title", course.seo_title), ("meta_description", course.meta_description))
        if v
    }
    if seo:
        root["seo"] = seo
    lesson_slugs: dict[int, str] = {}
    root["modules"] = []
    for m_index, module in enumerate(sorted(course.modules, key=lambda m: m.position)):
        name_part = re.sub("[^a-z0-9]+", "-", module.title.lower()).strip("-")[:40] or "module"
        folder = f"modules/{m_index + 1:02d}-{name_part}"
        entry: dict[str, Any] = {"title": module.title}
        if module.description:
            entry["description"] = module.description
        if module.objectives:
            entry["objectives"] = list(module.objectives)
        entry["lessons"] = []
        for l_index, lesson in enumerate(sorted(module.lessons, key=lambda x: x.position)):
            values = lesson_revisions.working(lesson)
            lesson_slugs[lesson.id] = lesson.slug
            front: dict[str, Any] = {"slug": lesson.slug, "title": values["title"]}
            if values.get("summary"):
                front["summary"] = values["summary"]
            if values.get("estimated_minutes"):
                front["estimated_minutes"] = values["estimated_minutes"]
            front["is_preview"] = bool(values.get("is_preview"))
            front["completion_required"] = bool(values.get("completion_required", True))
            body = md.from_blocks(
                [{k: v for k, v in b.items() if k != "uid"} for b in values.get("body") or []],
                media_path=lambda i: media.relative(i, 3),
            )
            name = f"lessons/{l_index + 1:02d}-{lesson.slug}.md"
            files[f"{folder}/{name}"] = "---\n" + _yaml(front) + "---\n\n" + body
            entry["lessons"].append({"file": name})
        files[f"{folder}/module.yaml"] = _yaml(entry)
        root["modules"].append({"folder": folder})
    assessments = db.session.scalars(
        select(Assessment).where(Assessment.course_id == course.id).order_by(Assessment.position)
    ).all()
    if assessments:
        root["assessments"] = []
    for a_index, assessment in enumerate(assessments):
        doc: dict[str, Any] = {"kind": assessment.kind, "title": assessment.title}
        if assessment.description:
            doc["description"] = assessment.description
        if assessment.lesson_id in lesson_slugs:
            doc["after_lesson"] = lesson_slugs[assessment.lesson_id]
        for key in ("passing_score", "max_attempts", "time_limit_minutes"):
            if getattr(assessment, key) is not None:
                doc[key] = getattr(assessment, key)
        doc["show_answers"] = assessment.show_answers
        doc["required_for_completion"] = assessment.required_for_completion
        if assessment.practice:
            doc["practice"] = True
        doc["questions"] = [
            _question(q) for q in sorted(assessment.questions, key=lambda q: q.position)
        ]
        name = f"assessments/{a_index + 1:02d}.yaml"
        files[name] = _yaml(doc)
        root["assessments"].append({"file": name})
    if media.missing:
        root["notes"] = [
            f"media:{i} could not be packed and is referenced by id." for i in media.missing
        ]
    files["programme.yaml"] = _yaml(root)
    files.update(media.files)
    return f"{course.slug}.zip", _zip(course.slug, files)


# ---- products ---------------------------------------------------------------------------


def product_export(product: Product, actor: User) -> tuple[str, bytes]:
    media = _Media()
    files: dict[str, bytes | str] = {}
    doc: dict[str, Any] = {
        "schema": "tpa.product/1",
        "mode": "create",
        "product_type": product.product_type,
        "slug": product.slug,
        "title": product.title,
    }
    for key in (
        "subtitle",
        "short_description",
        "format_label",
        "language",
        "edition",
        "sample_text",
    ):
        if getattr(product, key):
            doc[key] = getattr(product, key)
    if product.page_count:
        doc["page_count"] = product.page_count
    if product.audience:
        doc["audience"] = product.audience
    if product.benefits:
        doc["highlights"] = list(product.benefits)
    if product.outcomes:
        doc["outcomes"] = list(product.outcomes)
    if product.contents:
        doc["table_of_contents"] = list(product.contents)
    if product.related_article_slugs:
        doc["related_articles"] = list(product.related_article_slugs)
    if product.is_bundle and product.bundle_items:
        doc["includes"] = [
            i.product.slug for i in sorted(product.bundle_items, key=lambda i: i.position)
        ]
    if product.included:
        doc["included"] = list(product.included)
    if product.faq:
        doc["faq"] = list(product.faq)
    if product.author:
        doc["author"] = product.author.slug
    if product.categories:
        doc["categories"] = [c.slug for c in product.categories]
    if product.tags:
        doc["tags"] = [t.slug for t in product.tags]
    if product.description:
        files["description.md"] = md.from_blocks(product.description, media_path=media.path)
        doc["description_file"] = "description.md"

    def image(media_id):
        asset = db.session.get(MediaAsset, media_id)
        path = media.path(media_id)
        ref: dict[str, Any] = (
            {"media_id": media_id} if path.startswith("media:") else {"file": path}
        )
        if asset is not None and asset.alt_text:
            ref["alt"] = asset.alt_text
        return ref

    if product.cover_media_id:
        doc["cover_image"] = image(product.cover_media_id)
    if product.gallery:
        doc["preview_images"] = [image(i) for i in product.gallery]
    seo = {
        k: v
        for k, v in (("title", product.seo_title), ("meta_description", product.meta_description))
        if v
    }
    if seo:
        doc["seo"] = seo
    may_files = P.PRODUCTS_MANAGE_FILES.value in effective_permissions(actor)
    entries, omitted = [], []
    storage = get_private_storage()
    for file in product.files:
        if file.status != "active" or file.current_version_id is None:
            continue
        version = next((v for v in file.versions if v.id == file.current_version_id), None)
        if version is None:
            continue
        if not may_files:
            omitted.append(file.title)
            continue
        name = f"files/{file.public_id}-{version.original_filename}"
        with storage.path(version.storage_key).open("rb") as handle:
            files[name] = handle.read()
        entries.append(
            {"file": name, "title": file.title, "description": file.description}
            if file.description
            else {"file": name, "title": file.title}
        )
    if entries:
        doc["files"] = entries
    from ...models import ProductSample

    samples = []
    for sample in db.session.scalars(
        select(ProductSample)
        .where(ProductSample.product_id == product.id)
        .order_by(ProductSample.id)
    ):
        name = f"samples/{sample.public_id}.{sample.file_format}"
        with storage.path(sample.storage_key).open("rb") as handle:
            files[name] = handle.read()
        samples.append({"file": name, "title": sample.title})
    if samples:
        doc["samples"] = samples
    notes = ["Prices, orders and customer access are not exported."]
    if omitted:
        notes.append("Protected files omitted (needs products.manage_files): " + ", ".join(omitted))
    if media.missing:
        notes.append(
            "Some images are referenced by media id: " + ", ".join(map(str, media.missing))
        )
    doc["notes"] = notes
    files["product.yaml"] = _yaml(doc)
    files.update(media.files)
    return f"{product.slug}.zip", _zip(product.slug, files)


# ---- quote collections ------------------------------------------------------------------


_ATTRIBUTION = re.compile(r"^(.*\S)\s+—\s+([^,]+?)(?:,\s*(.+))?$")


def quotes_csv(article) -> tuple[str, str]:
    """A quote collection as CSV rows (re-importable as quotes)."""
    from ..admin import revisions

    values = revisions.working_values(article)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["text", "author", "source", "collection", "collection_slug"])
    for block in values.get("body") or []:
        if block.get("type") != "list":
            continue
        for item in block.get("items", []):
            match = _ATTRIBUTION.match(item)
            text, author, source = match.groups() if match else (item, "", None)
            writer.writerow(
                [
                    text,
                    author,
                    source or "",
                    values.get("title") or article.title,
                    values.get("slug") or article.slug,
                ]
            )
    return f"{article.slug}.csv", out.getvalue()
