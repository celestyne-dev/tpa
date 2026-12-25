"""Article (and quote collection) imports and exports: ``tpa.article/1`` and ``tpa.bundle/1``.

Accepted input:

- one article as Markdown with YAML front matter (pasted or a ``.md`` file);
- one article as JSON (``body_markdown`` or a ``body`` block list);
- a ZIP holding several articles (``*.md`` / ``*.json``, optionally listed in a
  ``manifest.yaml``) and the images they reference.

Every article is created as a draft through the normal CMS service
(``article_admin.create_article``): the same validation, revision history and audit log
as an article typed into the editor. Nothing is published and no site build is requested.
"""

from __future__ import annotations

import posixpath
from typing import Any

from sqlalchemy import func, select

from ...auth.permissions import Permission as P
from ...auth.rbac import effective_permissions
from ...cms.blocks import validate_blocks
from ...extensions import db
from ...models import Article, Author, MediaAsset, Tag, Topic, User
from ...schemas.admin import ArticleCreateSchema
from ...utils.errors import APIError, ValidationError
from ...utils.validation import SLUG_RE, slugify
from .. import audit_service, seo_service
from ..admin import article_admin, media_admin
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

SCHEMA = "tpa.article/1"
BUNDLE_SCHEMA = "tpa.bundle/1"
MAX_ARTICLES = 50
IMAGE_TYPES = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif")
# Temporary ids for package images until they are uploaded at commit.
TEMP_MEDIA_BASE = 2_000_000_000
KNOWN_FIELDS = {
    "schema",
    "mode",
    "content_type",
    "slug",
    "title",
    "subtitle",
    "excerpt",
    "author",
    "primary_topic",
    "category",
    "topics",
    "tags",
    "featured_image",
    "hero_image",
    "seo",
    "social",
    "source",
    "original_slug",
    "original_url",
    "related",
    "body",
    "body_markdown",
    "status",
    "published_at",
    "featured",
}


def _perms(actor: User) -> set[str]:
    return effective_permissions(actor)


class _ImageRefs:
    """Collects image references for one article; package files get temporary ids."""

    def __init__(self, package: Package, base: str, item: Item, registry: dict[str, int]):
        self.package, self.base, self.item, self.registry = package, base, item, registry
        self.meta: dict[int, dict[str, str]] = {}

    def resolve(self, ref: str, alt: str, caption: str, line: int) -> int | None:
        ref = ref.strip()
        if ref.startswith("media:"):
            return self._existing(ref[6:], line)
        if ref.startswith(("http://", "https://", "//", "data:")):
            self.item.errors.append(
                f"Line {line}: images must be in the media library (media:123) or in the "
                "package; web addresses are not downloaded."
            )
            return None
        try:
            path = self.package.resolve(ref, self.base)
        except ValidationError as exc:
            self.item.errors.append(f"Line {line}: {exc.message}")
            return None
        if path not in self.package.files:
            self.item.errors.append(f'Line {line}: the image "{ref}" is not in the package.')
            return None
        if not path.lower().endswith(IMAGE_TYPES):
            self.item.errors.append(f'Line {line}: "{ref}" is not a supported image type.')
            return None
        if len(self.package.files[path]) > MAX_IMAGE_BYTES:
            self.item.errors.append(f'Line {line}: "{ref}" is larger than 10 MB.')
            return None
        temp = self.registry.setdefault(path, TEMP_MEDIA_BASE + len(self.registry) + 1)
        self.meta.setdefault(temp, {"path": path, "alt": alt, "caption": caption})
        return temp

    def _existing(self, raw_id: str, line: int | str) -> int | None:
        if not raw_id.isdigit():
            self.item.errors.append(f"Line {line}: media references look like media:123.")
            return None
        asset = db.session.get(MediaAsset, int(raw_id))
        if (
            asset is None
            or asset.visibility != "public"
            or asset.status != "active"
            or not asset.mime_type.startswith("image/")
        ):
            self.item.errors.append(f"Line {line}: media:{raw_id} is not an active public image.")
            return None
        return asset.id


def _lookup(model, value: str):
    value = (value or "").strip()
    if not value:
        return None
    name_col = Author.display_name if model is Author else model.name
    return db.session.scalar(select(model).where(model.slug == value)) or db.session.scalar(
        select(model).where(func.lower(name_col) == value.lower())
    )


def _documents(package: Package, parsed: Parsed) -> list[tuple[str, str, dict[str, Any]]]:
    """(path, kind, manifest fields) for each article document in the package."""
    if package.format != "zip":
        return [(next(iter(package.files)), package.format, {})]
    manifest_path = next(
        (p for p in ("manifest.yaml", "manifest.yml", "manifest.json") if p in package.files),
        None,
    )
    if manifest_path:
        text = package.text(manifest_path)
        manifest = (
            load_json(text, "manifest.json")
            if manifest_path.endswith(".json")
            else load_yaml(text, manifest_path)
        )
        if not isinstance(manifest, dict):
            parsed.errors.append(f"{manifest_path} must be a mapping.")
            return []
        if manifest.get("schema") not in (BUNDLE_SCHEMA, None):
            parsed.errors.append(f"{manifest_path}: schema must be {BUNDLE_SCHEMA}.")
            return []
        docs = []
        defaults = manifest.get("defaults") if isinstance(manifest.get("defaults"), dict) else {}
        entries = manifest.get("items") or manifest.get("articles")
        for entry in as_list(entries):
            path = entry.get("file") if isinstance(entry, dict) else entry
            extra = (
                {k: v for k, v in entry.items() if k != "file"} if isinstance(entry, dict) else {}
            )
            try:
                clean = package.resolve(str(path))
            except ValidationError as exc:
                parsed.errors.append(f"{manifest_path}: {exc.message}")
                continue
            if clean not in package.files:
                parsed.errors.append(f'{manifest_path}: "{path}" is not in the package.')
                continue
            kind = "json" if clean.endswith(".json") else "markdown"
            docs.append((clean, kind, {"defaults": defaults, "overrides": extra}))
        if not docs:
            parsed.errors.append(f"{manifest_path} lists no articles (use `items:`).")
        return docs
    docs = [
        (p, "json" if p.endswith(".json") else "markdown", {})
        for p in sorted(package.files)
        if p.lower().endswith((".md", ".markdown", ".json"))
        and posixpath.basename(p).lower() not in ("readme.md", "readme.markdown")
    ]
    return docs


class ArticleImporter:
    kind = "article"
    label = "Articles"
    required_permissions = (P.ARTICLES_CREATE.value,)
    # Undoing someone else's import needs the delete permission; your own needs only create.
    undo_any_permission = P.ARTICLES_DELETE.value
    templates = [
        {"name": "article-example.md", "label": "Article (Markdown)"},
        {"name": "article-example.json", "label": "Article (JSON)"},
        {"name": "articles-bundle.zip", "label": "Several articles (ZIP)"},
    ]

    def check_slug(self, slug: str) -> str | None:
        status = seo_service.slug_status(slug, None)
        if not status["available"]:
            return f'"{slug}" is already used by another article.'
        if status.get("redirect_destination"):
            return f'"/articles/{slug}" is an active redirect; choose another slug.'
        return None

    # ---- parse --------------------------------------------------------------------------

    def parse(self, package: Package, actor: User) -> Parsed:
        parsed = Parsed()
        docs = _documents(package, parsed)
        if len(docs) > MAX_ARTICLES:
            parsed.errors.append(f"A package can hold at most {MAX_ARTICLES} articles.")
            docs = docs[:MAX_ARTICLES]
        registry: dict[str, int] = {}
        perms = _perms(actor)
        for index, (path, kind, manifest) in enumerate(docs):
            item = Item(index=index, type="article", source=path)
            try:
                self._parse_one(package, path, kind, item, registry, perms, manifest)
            except ValidationError as exc:
                item.errors.append(exc.message)
                for field_name, problems in (exc.details or {}).items():
                    for problem in problems if isinstance(problems, list) else [problems]:
                        item.errors.append(f"{field_name}: {problem}")
            parsed.items.append(item)
        if package.format == "zip":
            used = set(registry)
            docs_set = {p for p, _, _ in docs}
            extra = [
                p
                for p in package.files
                if p not in used and p not in docs_set and not p.startswith("manifest.")
            ]
            if extra:
                parsed.warnings.append(
                    f"{len(extra)} file(s) in the package are not used: "
                    + ", ".join(sorted(extra)[:10])
                )
        return parsed

    def _parse_one(self, package, path, kind, item: Item, registry, perms, manifest) -> None:
        text = package.text(path)
        if kind == "json":
            meta = load_json(text, path)
            if not isinstance(meta, dict):
                raise ValidationError(f"{path} must be a JSON object.")
            body_md = meta.get("body_markdown")
        else:
            meta, body_md = split_front_matter(text)
        if manifest:
            meta = {**manifest.get("defaults", {}), **meta, **manifest.get("overrides", {})}
        unknown = sorted(set(meta) - KNOWN_FIELDS)
        if unknown:
            item.warnings.append("Ignored unknown fields: " + ", ".join(unknown[:15]))
        if meta.get("schema") not in (None, SCHEMA):
            item.errors.append(f"schema must be {SCHEMA}.")
        if meta.get("mode", "create") != "create":
            item.errors.append(
                "Only mode: create is supported. To change an existing article, edit it in the "
                "CMS (updates by import are not enabled yet)."
            )
        for ignored in ("status", "published_at", "featured"):
            if meta.get(ignored) not in (None, "", False, "draft"):
                item.warnings.append(
                    f"{ignored} was ignored: imports always create drafts; publish in the CMS."
                )
        content_type = meta.get("content_type", "article")
        if content_type not in ("article", "quotes"):
            item.errors.append("content_type must be article or quotes.")
            content_type = "article"

        refs = _ImageRefs(package, path, item, registry)
        blocks: list[dict[str, Any]] = []
        h1 = None
        if isinstance(meta.get("body"), list):
            blocks = meta["body"]
        elif body_md is not None:
            conversion = md.to_blocks(str(body_md), refs.resolve)
            blocks, h1 = conversion.blocks, conversion.h1
            item.errors += conversion.errors
            item.warnings += conversion.warnings
        title = as_text(meta.get("title"), 200) or (h1 or "")
        if not title:
            item.errors.append("title is required (front matter `title:` or a `# Heading`).")
        elif h1 and meta.get("title") and h1.strip() != title:
            blocks.insert(0, {"type": "heading", "level": 2, "text": h1})
            item.warnings.append("The `# heading` differs from the title; kept as a heading.")
        slug = as_text(meta.get("slug"), 200)
        if not slug and title:
            slug = slugify(title)[:200].strip("-")
            item.warnings.append(f'No slug given; using "{slug}".')
        item.title, item.slug = title, slug
        if slug and not SLUG_RE.match(slug):
            item.errors.append("Slug: use lowercase letters, numbers and hyphens.")
        elif slug and (problem := self.check_slug(slug)):
            item.errors.append(f"Slug: {problem}")
        if title and db.session.scalar(
            select(Article.id).where(func.lower(Article.title) == title.lower())
        ):
            item.warnings.append("An article with this title already exists.")

        payload: dict[str, Any] = {"title": title, "slug": slug or None, "body": blocks}
        payload["content_type"] = content_type
        for key, limit in (("subtitle", 300), ("excerpt", 500)):
            try:
                value = as_text(meta.get(key), limit)
            except ValidationError as exc:
                item.errors.append(f"{key}: {exc.message}")
                continue
            if value:
                payload[key] = value
        if meta.get("source") in ("original", "migrated"):
            payload["source"] = meta["source"]
        if meta.get("original_slug"):
            payload["original_slug"] = as_text(meta["original_slug"], 200)

        # Taxonomy: existing records only (tags may be created by people who manage tags).
        if meta.get("author"):
            author = _lookup(Author, str(meta["author"]))
            if author is None or author.status != "active":
                item.warnings.append(f'Author "{meta["author"]}" was not found; left empty.')
            else:
                payload["author_id"] = author.id
        primary = meta.get("primary_topic") or meta.get("category")
        if primary:
            topic = _lookup(Topic, str(primary))
            if topic is None or topic.status == "archived":
                item.warnings.append(f'Topic "{primary}" was not found; left empty.')
            else:
                payload["primary_topic_id"] = topic.id
        topic_ids = []
        for value in as_list(meta.get("topics")):
            topic = _lookup(Topic, str(value))
            if topic is None or topic.status == "archived":
                item.warnings.append(f'Topic "{value}" was not found; skipped.')
            else:
                topic_ids.append(topic.id)
        if topic_ids:
            payload["secondary_topic_ids"] = topic_ids
        tag_ids, new_tags = [], []
        for value in as_list(meta.get("tags"))[:30]:
            tag = _lookup(Tag, str(value))
            if tag is not None:
                tag_ids.append(tag.id)
            elif P.TAGS_MANAGE.value in perms and str(value).strip():
                new_tags.append(str(value).strip()[:80])
            else:
                item.warnings.append(f'Tag "{value}" does not exist; skipped (needs tags.manage).')
        if tag_ids:
            payload["tag_ids"] = tag_ids
        if new_tags:
            item.warnings.append("New tags will be created: " + ", ".join(new_tags))

        image = meta.get("featured_image") or meta.get("hero_image")
        if image:
            image = {"file": image} if isinstance(image, str) else image
            if not isinstance(image, dict):
                item.errors.append("featured_image must be a file path or {file, alt}.")
            else:
                ref = image.get("file") or (
                    f"media:{image['media_id']}" if image.get("media_id") else ""
                )
                media_id = refs.resolve(str(ref), "", "", "front matter") if ref else None
                if media_id:
                    payload["featured_image_id"] = media_id
                    if media_id >= TEMP_MEDIA_BASE:
                        refs.meta[media_id].update(
                            {
                                k: as_text(image.get(k), lim)
                                for k, lim in (("alt", 300), ("caption", 500), ("credit", 200))
                                if image.get(k)
                            }
                        )
                    if not image.get("alt") and media_id >= TEMP_MEDIA_BASE:
                        item.warnings.append("The featured image has no alt text.")
        seo = meta.get("seo") if isinstance(meta.get("seo"), dict) else {}
        social = meta.get("social") if isinstance(meta.get("social"), dict) else {}
        for key, field_name, limit in (
            ("title", "seo_title", 200),
            ("meta_description", "meta_description", 320),
        ):
            value = as_text(seo.get(key), limit) if seo.get(key) else ""
            if value:
                payload[field_name] = value
        for key, field_name, limit in (
            ("title", "social_title", 200),
            ("description", "social_description", 320),
        ):
            value = as_text(social.get(key), limit) if social.get(key) else ""
            if value:
                payload[field_name] = value
        if seo.get("noindex") or seo.get("canonical_url"):
            if P.SEO_MANAGE.value in perms:
                if seo.get("noindex"):
                    payload["noindex"] = True
                if seo.get("canonical_url"):
                    payload["canonical_url"] = as_text(seo["canonical_url"], 500)
            else:
                item.warnings.append("noindex/canonical_url were ignored (needs seo.manage).")
        related_ids = []
        for value in as_list(meta.get("related"))[:4]:
            found = db.session.scalar(select(Article.id).where(Article.slug == str(value)))
            if found:
                related_ids.append(found)
            else:
                item.warnings.append(f'Related article "{value}" was not found; skipped.')
        if related_ids:
            blocks.append({"type": "related", "article_ids": related_ids})

        # Validate exactly as the editor would (package images carry temporary ids).
        errors = ArticleCreateSchema().validate(
            {k: v for k, v in payload.items() if k not in ("body", "source")} | {"body": []}
        )
        for field_name, problems in errors.items():
            for problem in problems if isinstance(problems, list) else [problems]:
                item.errors.append(f"{field_name}: {problem}")
        if not blocks:
            item.errors.append("The article has no content.")
        else:
            try:
                if content_type == "quotes":
                    from ..courses.content import validate_editorial_blocks

                    validate_editorial_blocks(blocks)
                else:
                    validate_blocks(blocks)
            except APIError as exc:
                for problem in _flatten(exc.details) or [exc.message]:
                    item.errors.append(f"Content: {problem}")
        item.summary = {
            "content_type": content_type,
            "subtitle": payload.get("subtitle", ""),
            "excerpt": payload.get("excerpt", ""),
            "blocks": len(blocks),
            "outline": [
                {"type": b.get("type"), "text": str(b.get("text") or b.get("title") or "")[:120]}
                for b in blocks[:60]
            ],
            "images": len(refs.meta),
            "author_id": payload.get("author_id"),
            "primary_topic_id": payload.get("primary_topic_id"),
            "tags": len(tag_ids) + len(new_tags),
            "status": "draft",
        }
        item.data = {"payload": payload, "images": refs.meta, "new_tags": new_tags}

    # ---- commit -------------------------------------------------------------------------

    def commit(self, package, parsed, actor, written) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        uploaded: dict[str, int] = {}  # package path -> media id
        for item in parsed.items:
            payload = dict(item.data["payload"])
            payload["slug"] = item.slug or payload.get("slug")
            mapping: dict[int, int] = {}
            for temp, meta in item.data["images"].items():
                path = meta["path"]
                if path not in uploaded:
                    asset, created = media_admin.upload(
                        package.files[path],
                        posixpath.basename(path),
                        {
                            k: v
                            for k, v in (
                                ("alt_text", meta.get("alt", "")),
                                ("caption", meta.get("caption", "")),
                                ("credit", meta.get("credit", "")),
                                ("title", item.title[:200]),
                            )
                            if v
                        },
                        actor,
                        written,
                    )
                    uploaded[path] = asset.id
                    if created:
                        records.append({"type": "media", "id": asset.id, "path": path})
                mapping[temp] = uploaded[path]
            payload["body"] = _remap(payload["body"], mapping)
            for field_name in ("featured_image_id", "social_image_id"):
                if payload.get(field_name) in mapping:
                    payload[field_name] = mapping[payload[field_name]]
            tag_ids = list(payload.get("tag_ids") or [])
            for name in item.data.get("new_tags", []):
                tag = _lookup(Tag, name) or _create_tag(name)
                tag_ids.append(tag.id)
            if tag_ids:
                payload["tag_ids"] = tag_ids
            article = article_admin.create_article(payload, actor)
            records.append(
                {
                    "type": "article",
                    "id": article.id,
                    "slug": article.slug,
                    "title": article.title,
                    "stamp": article.lock_version,
                }
            )
        return records

    # ---- undo ---------------------------------------------------------------------------

    def undo_problem(self, record: dict[str, Any]) -> str | None:
        if record["type"] == "media":
            return None  # checked after the articles are gone; kept when still in use
        article = db.session.get(Article, record["id"])
        if article is None:
            return None
        if article.status != "draft" or article.first_published_at or article.published_at:
            return "it has been published or scheduled"
        if article.lock_version != record.get("stamp") or article.pending_changes:
            return "it has been edited since the import"
        return None

    def undo(self, record: dict[str, Any], actor: User) -> list[tuple[str, bool]]:
        if record["type"] == "article":
            article = db.session.get(Article, record["id"])
            if article is not None:
                # undo_problem() has confirmed: an unchanged draft that was never published.
                audit_service.record(
                    "article.deleted",
                    "article",
                    article.id,
                    actor=actor,
                    details={
                        "title": article.title,
                        "slug": article.slug,
                        "reason": "import undone",
                    },
                )
                db.session.delete(article)
                db.session.flush()
            return []
        asset = db.session.get(MediaAsset, record["id"])
        if asset is None or media_admin.usages_for(asset):
            return []  # used elsewhere now: keep it
        return media_admin.delete(asset, actor)


def _create_tag(name: str) -> Tag:
    from ...utils.validation import slugify as _slugify

    base = _slugify(name)[:90] or "tag"
    slug, n = base, 2
    while db.session.scalar(select(Tag.id).where(Tag.slug == slug)):
        slug, n = f"{base}-{n}", n + 1
    tag = Tag(name=name[:80], slug=slug)
    db.session.add(tag)
    db.session.flush()
    return tag


def _remap(value: Any, mapping: dict[int, int]) -> Any:
    if not mapping:
        return value
    if isinstance(value, list):
        return [_remap(v, mapping) for v in value]
    if isinstance(value, dict):
        return {
            k: (mapping.get(v, v) if k == "media_id" and isinstance(v, int) else _remap(v, mapping))
            for k, v in value.items()
        }
    return value


def _flatten(details: Any) -> list[str]:
    if details is None:
        return []
    if isinstance(details, str):
        return [details]
    if isinstance(details, list):
        return [m for d in details for m in _flatten(d)]
    if isinstance(details, dict):
        return [
            f"{k}: {m}" if not str(k).isdigit() else f"block {int(k) + 1}: {m}"
            for k, v in details.items()
            for m in _flatten(v)
        ]
    return [str(details)]


register(ArticleImporter())


# ---- exports ----------------------------------------------------------------------------


def _front_matter(data: dict[str, Any]) -> str:
    import yaml

    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=1000).strip()


def article_export(article: Article, fmt: str = "markdown") -> tuple[str, str, str]:
    """(filename, mimetype, content) for an article's working copy, re-importable."""
    from ..admin import revisions

    values = revisions.working_values(article)
    body = values.get("body") or []
    meta: dict[str, Any] = {
        "schema": SCHEMA,
        "mode": "create",
        "content_type": article.content_type,
        "slug": values.get("slug") or article.slug,
        "title": values.get("title") or article.title,
    }
    for key in ("subtitle", "excerpt"):
        if values.get(key):
            meta[key] = values[key]
    if article.author:
        meta["author"] = article.author.slug
    if article.primary_topic:
        meta["primary_topic"] = article.primary_topic.slug
    if article.secondary_topics:
        meta["topics"] = [t.slug for t in article.secondary_topics]
    if article.tags:
        meta["tags"] = [t.slug for t in article.tags]
    if values.get("featured_image_id"):
        asset = db.session.get(MediaAsset, values["featured_image_id"])
        meta["featured_image"] = {"media_id": values["featured_image_id"]}
        if asset is not None and asset.alt_text:
            meta["featured_image"]["alt"] = asset.alt_text
    seo = {
        k: values[f]
        for k, f in (("title", "seo_title"), ("meta_description", "meta_description"))
        if values.get(f)
    }
    if seo:
        meta["seo"] = seo
    social = {
        k: values[f]
        for k, f in (("title", "social_title"), ("description", "social_description"))
        if values.get(f)
    }
    if social:
        meta["social"] = social
    related = [b for b in body if b.get("type") == "related"]
    if related:
        slugs = db.session.scalars(
            select(Article.slug).where(Article.id.in_(related[0]["article_ids"]))
        ).all()
        meta["related"] = list(slugs)
    if fmt == "json":
        import json

        meta["body"] = [b for b in body if b.get("type") != "related"]
        return (
            f"{meta['slug']}.json",
            "application/json",
            json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
        )
    if any(b.get("type") == "gallery" for b in body):
        meta["note"] = "Galleries are only kept in the JSON export."
    text = "---\n" + _front_matter(meta) + "\n---\n\n" + md.from_blocks(body)
    return f"{meta['slug']}.md", "text/markdown; charset=utf-8", text


def duplicate_article(article: Article, actor: User) -> Article:
    """A new draft copy of the working version (same content, new slug, no history)."""
    from ..admin import revisions

    values = revisions.working_values(article)
    base = f"{values.get('slug') or article.slug}-copy"[:190]
    slug, n = base, 2
    while db.session.scalar(select(Article.id).where(Article.slug == slug)):
        slug, n = f"{base}-{n}", n + 1
    payload: dict[str, Any] = {
        "content_type": article.content_type,
        "title": f"{values.get('title') or article.title} (copy)"[:200],
        "slug": slug,
        "body": values.get("body") or [],
    }
    for key in (
        "subtitle",
        "excerpt",
        "featured_image_id",
        "social_image_id",
        "seo_title",
        "meta_description",
        "social_title",
        "social_description",
    ):
        if values.get(key):
            payload[key] = values[key]
    if article.author_id:
        payload["author_id"] = article.author_id
    if article.primary_topic_id:
        payload["primary_topic_id"] = article.primary_topic_id
    if article.secondary_topics:
        payload["secondary_topic_ids"] = [t.id for t in article.secondary_topics]
    if article.tags:
        payload["tag_ids"] = [t.id for t in article.tags]
    copy = article_admin.create_article(payload, actor)
    audit_service.record(
        "article.duplicated",
        "article",
        copy.id,
        actor=actor,
        details={"from": article.id, "slug": copy.slug},
    )
    return copy
