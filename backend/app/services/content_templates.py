"""Saved content templates (Publishing Studio phase 2).

A template is a Publishing Studio package (text files) plus library metadata. Three
sources: built-in **system** templates (read-only, from ``app/data/content_templates``),
**private** templates (owner only) and **shared** templates (every editor who may create
that content type).

Using a template renders the restricted placeholders, then runs the normal importer
preview + commit, so the result is a new *draft* created by the existing services, listed
in the import history and undoable there. Templates never hold customer, learner, order,
payment, subscriber or private-file data: packages are text only, and "save as template"
strips prices, paid files, samples, images, enrolments and sending settings.

Placeholders: ``{{ name }}`` for the names in ``PLACEHOLDERS`` only. Values are plain text
(one line, no braces or backslashes; straight double quotes become typographic ones), so
nothing can be executed, evaluated or injected into the package structure. Unfilled
placeholders stay visible and block publication.
"""

from __future__ import annotations

import io
import json
import re
import secrets
import zipfile
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select

from ..auth.permissions import Permission as P
from ..auth.rbac import effective_permissions
from ..extensions import db
from ..models import ContentTemplate, User
from ..models.learning_paths import TEMPLATE_TYPES, TEMPLATE_VISIBILITY
from ..utils.errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from ..utils.validation import SLUG_RE, plain_text_problem, slugify
from . import audit_service
from .serializers import iso

SCHEMA = "tpa.template/1"
PLACEHOLDERS = (
    "title",
    "author",
    "topic",
    "audience",
    "publication_date",
    "introduction",
    "learning_objectives",
    "call_to_action",
    "edition",
    "quote",
    "source",
)
PLACEHOLDER_RE = re.compile(r"\{\{\s*(" + "|".join(PLACEHOLDERS) + r")\s*\}\}")
MAX_FILES = 120
MAX_BYTES = 512 * 1024
# content type -> (importer kind, permission needed to create it)
TYPES: dict[str, tuple[str, P]] = {
    "article": ("article", P.ARTICLES_CREATE),
    "quotes": ("quotes", P.ARTICLES_CREATE),
    "affirmations": ("quotes", P.ARTICLES_CREATE),
    "course": ("programme", P.COURSES_CREATE),
    "masterclass": ("programme", P.COURSES_CREATE),
    "workshop": ("programme", P.COURSES_CREATE),
    "series": ("programme", P.COURSES_CREATE),
    "challenge": ("programme", P.COURSES_CREATE),
    "guided_programme": ("programme", P.COURSES_CREATE),
    "learning_path": ("learning_path", P.COURSES_CREATE),
    "product": ("product", P.PRODUCTS_CREATE),
    "newsletter": ("newsletter", P.NEWSLETTERS_CREATE),
    "page": ("page", P.PAGES_CREATE),
}
assert set(TYPES) == set(TEMPLATE_TYPES)
ADMIN_PERMISSION = P.USERS_MANAGE  # may manage anyone's shared templates


def find_placeholders(*values: Any) -> list[str]:
    found: set[str] = set()

    def walk(v: Any) -> None:
        if isinstance(v, str):
            found.update(m.group(1) for m in PLACEHOLDER_RE.finditer(v))
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, (list, tuple)):
            for x in v:
                walk(x)

    for v in values:
        walk(v)
    return sorted(found)


def placeholder_issue(*values: Any) -> str | None:
    """A publication blocker when template placeholders are still present."""
    left = find_placeholders(*values)
    if left:
        return "Replace the template placeholders before publishing: " + ", ".join(
            "{{ " + p + " }}" for p in left
        )
    return None


def _granted(actor: User) -> set[str]:
    return effective_permissions(actor)


def allowed_types(actor: User) -> list[str]:
    granted = _granted(actor)
    return [t for t, (_k, perm) in TYPES.items() if perm.value in granted]


def _require_type(actor: User, content_type: str) -> None:
    if content_type not in TYPES:
        raise ValidationError(details={"content_type": ["Choose a supported content type."]})
    if TYPES[content_type][1].value not in _granted(actor):
        raise ForbiddenError("You can't create this type of content.")


# ---- system templates ------------------------------------------------------------------


def _system() -> dict[str, dict[str, Any]]:
    from ..data.content_templates import system_templates

    return {t["key"]: t for t in system_templates()}


def _system_dict(t: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": f"system:{t['key']}",
        "name": t["name"],
        "description": t["description"],
        "content_type": t["content_type"],
        "folder": t["folder"],
        "scope": "system",
        "visibility": "system",
        "status": "active",
        "version": 1,
        "owner": None,
        "created_at": None,
        "updated_at": None,
        "files": sorted(t["files"]),
        "placeholders": find_placeholders(list(t["files"].values())),
        "can_edit": False,
    }


# ---- library ----------------------------------------------------------------------------


def _can_edit(t: ContentTemplate, actor: User) -> bool:
    return t.owner_id == actor.id or (
        t.visibility == "shared" and ADMIN_PERMISSION.value in _granted(actor)
    )


def template_dict(t: ContentTemplate, actor: User, *, full: bool = False) -> dict[str, Any]:
    files = (t.package or {}).get("files") or {}
    data = {
        "id": t.id,
        "public_id": t.public_id,
        "name": t.name,
        "description": t.description,
        "content_type": t.content_type,
        "folder": t.folder,
        "scope": "private" if t.visibility == "private" else "shared",
        "visibility": t.visibility,
        "status": t.status,
        "version": t.version,
        "owner": {"id": t.owner.id, "name": t.owner.display_name} if t.owner is not None else None,
        "thumbnail_media_id": t.thumbnail_media_id,
        "created_at": iso(t.created_at),
        "updated_at": iso(t.updated_at),
        "files": sorted(files),
        "placeholders": find_placeholders(list(files.values())),
        "source": {"type": t.source_type, "id": t.source_id} if t.source_type else None,
        "can_edit": _can_edit(t, actor),
    }
    if full:
        data["package"] = {"kind": (t.package or {}).get("kind"), "files": files}
    return data


def _visible(actor: User):
    return or_(ContentTemplate.visibility == "shared", ContentTemplate.owner_id == actor.id)


def list_templates(actor: User, args: dict[str, Any]) -> dict[str, Any]:
    types = allowed_types(actor)
    wanted = args.get("content_type")
    if wanted:
        types = [t for t in types if t == wanted]
    q = (args.get("q") or "").strip().lower()[:100]
    scope = args.get("scope")
    items: list[dict[str, Any]] = []
    if scope in (None, "", "system"):
        for t in _system().values():
            if t["content_type"] in types and (
                not q or q in t["name"].lower() or q in t["description"].lower()
            ):
                items.append(_system_dict(t))
    if scope != "system":
        stmt = select(ContentTemplate).where(
            _visible(actor), ContentTemplate.content_type.in_(types)
        )
        if args.get("status") == "archived":
            stmt = stmt.where(ContentTemplate.status == "archived")
        elif args.get("status") != "all":
            stmt = stmt.where(ContentTemplate.status == "active")
        if scope == "private":
            stmt = stmt.where(
                ContentTemplate.owner_id == actor.id, ContentTemplate.visibility == "private"
            )
        elif scope == "shared":
            stmt = stmt.where(ContentTemplate.visibility == "shared")
        if q:
            like = f"%{q}%"
            from sqlalchemy import func

            stmt = stmt.where(
                func.lower(ContentTemplate.name).like(like)
                | func.lower(ContentTemplate.description).like(like)
            )
        for t in db.session.scalars(stmt.order_by(ContentTemplate.updated_at.desc()).limit(300)):
            items.append(template_dict(t, actor))
    return {"items": items, "types": allowed_types(actor), "placeholders": list(PLACEHOLDERS)}


def get_template(ref: str | int, actor: User) -> ContentTemplate | dict[str, Any]:
    """A saved template the actor may see, or a system template dict."""
    if isinstance(ref, str) and ref.startswith("system:"):
        t = _system().get(ref[7:])
        if t is None or t["content_type"] not in allowed_types(actor):
            raise NotFoundError("Template not found.")
        return t
    try:
        tid = int(ref)
    except (TypeError, ValueError):
        raise NotFoundError("Template not found.") from None
    t = db.session.get(ContentTemplate, tid)
    if (
        t is None
        or (t.visibility != "shared" and t.owner_id != actor.id)
        or t.content_type not in allowed_types(actor)
    ):
        raise NotFoundError("Template not found.")
    return t


def detail(ref: str | int, actor: User) -> dict[str, Any]:
    t = get_template(ref, actor)
    if isinstance(t, dict):
        return {
            **_system_dict(t),
            "package": {"kind": TYPES[t["content_type"]][0], "files": t["files"]},
        }
    return template_dict(t, actor, full=True)


# ---- validation -----------------------------------------------------------------------


def _clean_files(files: Any) -> dict[str, str]:
    if not isinstance(files, dict) or not files:
        raise ValidationError(details={"package": ["A template needs at least one file."]})
    if len(files) > MAX_FILES:
        raise ValidationError(details={"package": [f"At most {MAX_FILES} files."]})
    from .imports.package import check_relative_path

    out, total = {}, 0
    for name, text in files.items():
        try:
            path = check_relative_path(name)
        except ValidationError as exc:
            raise ValidationError(details={"package": [exc.message]}) from None
        if not isinstance(text, str):
            raise ValidationError(details={"package": [f"{path}: templates hold text files only."]})
        if not path.lower().endswith((".md", ".markdown", ".yaml", ".yml", ".json", ".csv")):
            raise ValidationError(
                details={"package": [f"{path}: use .md, .yaml, .json or .csv files."]}
            )
        total += len(text.encode("utf-8"))
        out[path] = text
    if total > MAX_BYTES:
        raise ValidationError(details={"package": ["The template is larger than 512 KB."]})
    return out


def _clean_meta(data: dict[str, Any], errors: dict[str, Any], *, partial: bool) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for field, limit, required in (
        ("name", 160, True),
        ("description", 600, False),
        ("folder", 80, False),
    ):
        if field not in data:
            if required and not partial:
                errors[field] = ["Required."]
            continue
        value = data[field]
        if not isinstance(value, str) or (required and not value.strip()):
            errors[field] = ["Required." if required else "Must be text."]
            continue
        value = value.strip()
        if len(value) > limit or plain_text_problem(value):
            errors[field] = [f"Plain text of at most {limit} characters."]
            continue
        clean[field] = value
    if "visibility" in data:
        if data["visibility"] not in TEMPLATE_VISIBILITY:
            errors["visibility"] = ["Choose private or shared."]
        else:
            clean["visibility"] = data["visibility"]
    if "thumbnail_media_id" in data:
        v = data["thumbnail_media_id"]
        if v is not None and (not isinstance(v, int) or isinstance(v, bool)):
            errors["thumbnail_media_id"] = ["Choose an image."]
        else:
            clean["thumbnail_media_id"] = v
    return clean


def _validate_package(content_type: str, files: dict[str, str], actor: User) -> list[str]:
    """Dry-run the importer on the template (placeholders filled with sample text)."""
    from .imports.engine import get_importer

    importer = get_importer(TYPES[content_type][0])
    sample = {p: "Sample" for p in PLACEHOLDERS}
    package = _package(render(files, sample))
    nested = db.session.begin_nested()
    try:
        parsed = importer.parse(package, actor)
    finally:
        nested.rollback()
    problems = list(parsed.errors)
    for item in parsed.items:
        problems += [e for e in item.errors if not e.startswith("Slug")]
    return problems


def create(
    data: dict[str, Any], actor: User, *, source: tuple[str, int] | None = None
) -> ContentTemplate:
    if not isinstance(data, dict):
        raise ValidationError("Send a JSON object.")
    content_type = data.get("content_type")
    _require_type(actor, content_type)
    errors: dict[str, Any] = {}
    clean = _clean_meta(data, errors, partial=False)
    if errors:
        raise ValidationError("Some fields need attention.", details=errors)
    files = _clean_files((data.get("package") or {}).get("files"))
    problems = _validate_package(content_type, files, actor)
    if problems:
        raise ValidationError("The template can't be used yet.", details={"package": problems[:20]})
    t = ContentTemplate(
        public_id=secrets.token_hex(8),
        content_type=content_type,
        owner_id=actor.id,
        updated_by_id=actor.id,
        package={"kind": TYPES[content_type][0], "files": files},
        source_type=source[0] if source else "",
        source_id=source[1] if source else None,
        **clean,
    )
    db.session.add(t)
    db.session.flush()
    audit_service.record(
        "content_template.created",
        "content_template",
        t.id,
        actor=actor,
        details={"name": t.name, "type": t.content_type, "visibility": t.visibility},
    )
    return t


def _editable(ref: Any, actor: User) -> ContentTemplate:
    t = get_template(ref, actor)
    if isinstance(t, dict):
        raise ForbiddenError("System templates are read-only; duplicate one to change it.")
    if not _can_edit(t, actor):
        raise ForbiddenError("Only the owner can change this template.")
    return t


def update(ref: Any, data: dict[str, Any], actor: User) -> ContentTemplate:
    t = _editable(ref, actor)
    if t.status == "archived":
        raise ConflictError("Restore this template before editing it.")
    if data.get("version") is not None and data["version"] != t.version:
        raise ConflictError(
            "This template changed since you opened it.",
            details={"code": "edit_conflict", "version": t.version},
        )
    errors: dict[str, Any] = {}
    clean = _clean_meta(data, errors, partial=True)
    if errors:
        raise ValidationError("Some fields need attention.", details=errors)
    if "package" in data:
        files = _clean_files((data.get("package") or {}).get("files"))
        problems = _validate_package(t.content_type, files, actor)
        if problems:
            raise ValidationError(
                "The template can't be used yet.", details={"package": problems[:20]}
            )
        t.package = {"kind": TYPES[t.content_type][0], "files": files}
    if clean.get("visibility") == "shared" and t.owner_id != actor.id:
        clean.pop("visibility")
    for k, v in clean.items():
        setattr(t, k, v)
    t.version += 1
    t.updated_by_id = actor.id
    audit_service.record(
        "content_template.updated",
        "content_template",
        t.id,
        actor=actor,
        details={
            "version": t.version,
            "fields": sorted(set(clean) | ({"package"} if "package" in data else set())),
        },
    )
    return t


def set_status(ref: Any, archived: bool, actor: User) -> ContentTemplate:
    t = _editable(ref, actor)
    t.status = "archived" if archived else "active"
    t.archived_at = datetime.now(UTC) if archived else None
    t.version += 1
    audit_service.record(
        f"content_template.{'archived' if archived else 'restored'}",
        "content_template",
        t.id,
        actor=actor,
    )
    return t


def duplicate(ref: Any, actor: User, name: str | None = None) -> ContentTemplate:
    t = get_template(ref, actor)
    if isinstance(t, dict):
        data = {
            "name": name or f"{t['name']} (my copy)",
            "description": t["description"],
            "folder": t["folder"],
            "content_type": t["content_type"],
            "package": {"files": t["files"]},
        }
    else:
        data = {
            "name": name or f"{t.name} (copy)"[:160],
            "description": t.description,
            "folder": t.folder,
            "content_type": t.content_type,
            "package": {"files": (t.package or {}).get("files") or {}},
        }
    data["visibility"] = "private"
    return create(data, actor)


# ---- placeholders and packages -------------------------------------------------------------


def _clean_value(name: str, value: Any) -> str:
    if not isinstance(value, str):
        raise ValidationError(details={"values": {name: ["Must be text."]}})
    value = value.strip()
    if "\n" in value or "\r" in value or len(value) > 300:
        raise ValidationError(details={"values": {name: ["One line of at most 300 characters."]}})
    if any(ch in value for ch in "{}\\") or any(ord(ch) < 32 for ch in value):
        raise ValidationError(
            details={"values": {name: ["Plain text without braces or backslashes."]}}
        )
    if problem := plain_text_problem(value):
        raise ValidationError(details={"values": {name: [problem]}})
    return value.replace('"', "”")


def render(files: dict[str, str], values: dict[str, Any]) -> dict[str, str]:
    """Replace known placeholders with plain-text values; unknown names stay untouched."""
    clean = {
        k: _clean_value(k, v)
        for k, v in (values or {}).items()
        if k in PLACEHOLDERS and v not in (None, "")
    }

    def sub(match: re.Match) -> str:
        return clean.get(match.group(1), match.group(0))

    return {path: PLACEHOLDER_RE.sub(sub, text) for path, text in files.items()}


def _package(files: dict[str, str]):
    from .imports.package import read_upload

    if len(files) == 1:
        ((name, text),) = files.items()
        return read_upload(b"", name, text=text)
    return read_upload(_zip(files), "template.zip")


def _zip(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in sorted(files.items()):
            zf.writestr(name, text)
    return buf.getvalue()


def _files_and_type(t: ContentTemplate | dict[str, Any]) -> tuple[dict[str, str], str]:
    if isinstance(t, dict):
        return t["files"], t["content_type"]
    return (t.package or {}).get("files") or {}, t.content_type


def use(ref: Any, data: dict[str, Any], actor: User) -> dict[str, Any]:
    """Create a new draft from a template through the importer (preview + commit)."""
    from .imports import engine

    t = get_template(ref, actor)
    if not isinstance(t, dict) and t.status == "archived":
        raise ConflictError("Archived templates can't be used; restore it first.")
    files, content_type = _files_and_type(t)
    _require_type(actor, content_type)
    kind = TYPES[content_type][0]
    values = data.get("values") or {}
    if not isinstance(values, dict):
        raise ValidationError(details={"values": ["Use an object of placeholder values."]})
    rendered = render(files, values)
    slug = data.get("slug")
    if slug is not None and (
        not isinstance(slug, str) or not SLUG_RE.match(slug) or len(slug) > 200
    ):
        raise ValidationError(details={"slug": ["Use lowercase letters, numbers and hyphens."]})
    title = values.get("title") if isinstance(values.get("title"), str) else ""
    if len(rendered) == 1:
        ((name, text),) = rendered.items()
        job = engine.preview(kind, actor, filename=name, text=text)
    else:
        job = engine.preview(kind, actor, data=_zip(rendered), filename="template.zip")
    items = (job.preview or {}).get("items") or []
    overrides: dict[str, Any] = {"allow_duplicate": True}
    if items and items[0].get("slug") is not None and kind != "newsletter":
        wanted = slug or _free_slug(
            engine.get_importer(kind), slugify(title) or items[0].get("slug") or content_type
        )
        overrides["items"] = [{"index": 0, "slug": wanted}]
    db.session.commit()  # keep the preview even if the commit below is refused
    job = engine.commit(job.id, actor, overrides)
    created = [r for r in job.records if r.get("type") != "media"]
    audit_service.record(
        "content_template.used",
        "content_template",
        t.id if not isinstance(t, dict) else None,
        actor=actor,
        details={
            "template": t["key"] if isinstance(t, dict) else t.id,
            "import": job.id,
            "created": created[:5],
        },
    )
    db.session.commit()
    return {
        "import_id": job.id,
        "created": created,
        "unresolved": find_placeholders(list(rendered.values())),
    }


def _free_slug(importer, base: str) -> str:
    base = (base or "draft")[:190]
    slug, n = base, 2
    while importer.check_slug(slug):
        slug, n = f"{base}-{n}", n + 1
    return slug


# ---- save existing content as a template --------------------------------------------------

_IMAGE_LINE = re.compile(r"^!\[[^\]]*\]\([^)]*\)\s*$", re.M)
_PAID_BLOCKS = re.compile(r"^::: (download|audio)\n.*?^:::\n?", re.M | re.S)
_FORBIDDEN_KEYS = {
    "prices",
    "files",
    "samples",
    "price",
    "sku",
    "cover_image",
    "mockup_image",
    "gallery",
    "cover",
    "thumbnail",
    "featured_image",
    "social_image",
    "product",
    "status",
    "publish_at",
}


def _scrub_text(text: str) -> str:
    text = _PAID_BLOCKS.sub("", text)
    return _IMAGE_LINE.sub("", text)


def _scrub_yaml(text: str) -> str:
    import yaml

    from .imports.package import load_yaml

    data = load_yaml(text, "template")
    for key in list(data):
        if key in _FORBIDDEN_KEYS:
            data.pop(key)
    if isinstance(data.get("access"), dict):
        data["access"] = {"type": data["access"].get("type", "free")}
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=1000)


def _front(text: str) -> str:
    import yaml

    from .imports.package import split_front_matter

    meta, body = split_front_matter(text)
    for key in list(meta):
        if key in _FORBIDDEN_KEYS:
            meta.pop(key)
    meta.pop("slug", None)
    front = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True, width=1000).strip()
    return f"---\n{front}\n---\n\n{_scrub_text(body).strip()}\n"


def package_from(content_type: str, content_id: int, actor: User) -> tuple[str, dict[str, str]]:
    """(template content type, text files) for an existing item, without sensitive data."""
    from ..models import Article, Campaign, Course, LearningPath, Product

    if content_type == "article":
        from .imports.articles import article_export

        article = db.session.get(Article, content_id)
        if article is None:
            raise NotFoundError("Article not found.")
        _filename, _mime, text = article_export(article, "markdown")
        ctype = "quotes" if article.content_type == "quotes" else "article"
        return ctype, {"article.md": _front(text)}
    if content_type == "course":
        from .imports.exports import programme_export

        course = db.session.get(Course, content_id)
        if course is None:
            raise NotFoundError("Course not found.")
        _name, data = programme_export(course)
        files: dict[str, str] = {}
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            for info in zf.infolist():
                name = info.filename.split("/", 1)[-1]  # drop the export's root folder
                if name.startswith("media/") or info.is_dir() or not name:
                    continue  # images are not copied into templates
                text = zf.read(info.filename).decode("utf-8")
                if name.endswith(".md"):
                    text = _front(text) if text.startswith("---") else _scrub_text(text)
                elif name.endswith((".yaml", ".yml")):
                    text = _scrub_yaml(text)
                files[name] = text
        # Lessons keep their own slugs (unique within the course).
        for name, text in list(files.items()):
            if "/lessons/" in name and not text.startswith("---\nslug"):
                stem = name.rsplit("/", 1)[1].rsplit(".", 1)[0].split("-", 1)[-1]
                files[name] = text.replace("---\n", f"---\nslug: {stem}\n", 1)
        return course.format, files
    if content_type == "product":
        from .imports.exports import product_export

        product = db.session.get(Product, content_id)
        if product is None:
            raise NotFoundError("Product not found.")
        _name, data = product_export(product, actor)
        files = {}
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            for full in zf.namelist():
                name = full.split("/", 1)[-1]
                if name.endswith(".yaml") and "/" not in name:
                    files[name] = _scrub_yaml(zf.read(full).decode("utf-8"))
                elif name.endswith(".md") and "/" not in name:
                    files[name] = _scrub_text(zf.read(full).decode("utf-8"))
        text = files.get("product.yaml", "")
        files["product.yaml"] = re.sub(r"^slug:.*\n", "", text, flags=re.M)
        return "product", files
    if content_type == "newsletter":
        import yaml

        from .imports import markdown as md

        campaign = db.session.get(Campaign, content_id)
        if campaign is None:
            raise NotFoundError("Newsletter not found.")
        meta = {
            "schema": "tpa.newsletter/1",
            "title": campaign.name,
            "subject": campaign.subject,
            "preview_text": campaign.preheader,
            "ctas": campaign.ctas or [],
        }
        blocks = [b for b in campaign.blocks or [] if b.get("type") != "image"]
        front = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True, width=1000).strip()
        return "newsletter", {"edition.md": f"---\n{front}\n---\n\n{md.from_blocks(blocks)}\n"}
    if content_type == "learning_path":
        from .imports.learning_paths import export_markdown

        path = db.session.get(LearningPath, content_id)
        if path is None:
            raise NotFoundError("Learning path not found.")
        return "learning_path", {"path.md": _front(export_markdown(path))}
    raise ValidationError(
        details={"content_type": ["This content type can't be saved as a template."]}
    )


def save_from(data: dict[str, Any], actor: User) -> ContentTemplate:
    source_type = data.get("source_type")
    source_id = data.get("source_id")
    if not isinstance(source_id, int) or isinstance(source_id, bool):
        raise ValidationError(details={"source_id": ["Choose the content to save."]})
    ctype, files = package_from(source_type, source_id, actor)
    payload = {
        "name": data.get("name") or "Untitled template",
        "description": data.get("description", ""),
        "folder": data.get("folder", ""),
        "visibility": data.get("visibility", "private"),
        "content_type": ctype,
        "package": {"files": files},
    }
    return create(payload, actor, source=(source_type, source_id))


# ---- template exchange ---------------------------------------------------------------------


def export_json(ref: Any, actor: User) -> tuple[str, str]:
    d = detail(ref, actor)
    doc = {
        "schema": SCHEMA,
        "name": d["name"],
        "description": d["description"],
        "content_type": d["content_type"],
        "folder": d["folder"],
        "files": d["package"]["files"],
    }
    name = slugify(d["name"]) or "template"
    return f"{name}.template.json", json.dumps(doc, ensure_ascii=False, indent=2)


def import_json(text: str, actor: User) -> ContentTemplate:
    try:
        doc = json.loads(text)
    except (ValueError, TypeError):
        raise ValidationError("This is not a template file (JSON).") from None
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise ValidationError(f"Template files use schema {SCHEMA}.")
    return create(
        {
            "name": doc.get("name") or "Imported template",
            "description": doc.get("description") or "",
            "folder": doc.get("folder") or "",
            "content_type": doc.get("content_type"),
            "visibility": "private",
            "package": {"files": doc.get("files")},
        },
        actor,
    )
