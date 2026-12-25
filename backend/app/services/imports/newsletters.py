"""Newsletter edition imports (``tpa.newsletter/1``) into draft campaigns.

One edition as Markdown with YAML front matter (or JSON), optionally in a ZIP with its
images. Created with ``newsletter.campaigns.create_campaign`` as a **draft**: it is never
approved, scheduled or sent by an import — those stay separate, explicit actions with their
own permissions, and subscriber lists, consent records, unsubscribe links and delivery
settings are not touched.

Front matter: ``subject``, ``preview_text``, ``title`` (internal edition name),
``featured_articles`` (up to 6 slugs), ``products`` (up to 4 slugs), ``courses`` (slugs,
added as call-to-action blocks), ``quotes`` (``[{text, author}]``), ``ctas`` (up to 3
``{label, href}``), ``closing`` (Markdown). The body is the introduction and main editorial
content; email-safe blocks only (paragraphs, headings, quotes, callouts, lists, dividers,
images, buttons, CTAs).
"""

from __future__ import annotations

import posixpath
from typing import Any

from sqlalchemy import select

from ...auth.permissions import Permission as P
from ...extensions import db
from ...models import Article, Campaign, Course, MediaAsset, Product, User
from ...utils.errors import APIError, ValidationError
from .. import audit_service
from ..admin import media_admin
from ..newsletter import campaigns
from ..newsletter.render import EMAIL_BLOCK_TYPES, validate_email_blocks
from . import markdown as md
from .articles import _flatten
from .engine import Item, Parsed, register
from .package import MAX_IMAGE_BYTES, Package, as_list, load_json, split_front_matter

SCHEMA = "tpa.newsletter/1"
IMAGE_TYPES = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif")
TEMP = 2_000_000_000
KNOWN = {
    "schema",
    "mode",
    "title",
    "name",
    "subject",
    "preview_text",
    "preheader",
    "featured_articles",
    "products",
    "courses",
    "quotes",
    "resources",
    "ctas",
    "closing",
    "body",
    "body_markdown",
    "status",
    "send_at",
    "scheduled_at",
    "segment",
}


class NewsletterImporter:
    kind = "newsletter"
    label = "Newsletter editions"
    required_permissions = (P.NEWSLETTERS_CREATE.value,)
    undo_any_permission = P.NEWSLETTERS_EDIT.value
    templates = [{"name": "newsletter-example.md", "label": "Newsletter edition (Markdown)"}]

    def check_slug(self, slug: str) -> str | None:  # campaigns have no public slug
        return None

    def parse(self, package: Package, actor: User) -> Parsed:
        parsed = Parsed()
        item = Item(index=0, type="newsletter")
        parsed.items.append(item)
        docs = [p for p in package.files if p.lower().endswith((".md", ".markdown", ".json"))]
        if len(docs) != 1:
            item.errors.append("A newsletter package holds exactly one .md or .json edition.")
            return parsed
        source = docs[0]
        item.source = source
        text = package.text(source)
        try:
            if source.endswith(".json"):
                meta = load_json(text, source)
                if not isinstance(meta, dict):
                    raise ValidationError("The JSON must be an object.")
                body_md = meta.get("body_markdown") or ""
            else:
                meta, body_md = split_front_matter(text)
        except ValidationError as exc:
            item.errors.append(exc.message)
            return parsed
        unknown = sorted(set(meta) - KNOWN)
        if unknown:
            item.warnings.append("Ignored unknown fields: " + ", ".join(unknown))
        if meta.get("schema") not in (None, SCHEMA):
            item.errors.append(f"schema must be {SCHEMA}.")
        for ignored in ("status", "send_at", "scheduled_at", "segment"):
            if meta.get(ignored):
                item.warnings.append(
                    f"{ignored} was ignored: imports never approve, schedule or send; "
                    "choose the audience and send in the newsletter editor."
                )
        images: dict[str, int] = {}

        def resolve(ref, alt, caption, line):
            ref = ref.strip()
            if ref.startswith("media:"):
                raw = ref[6:]
                asset = db.session.get(MediaAsset, int(raw)) if raw.isdigit() else None
                if asset is None or asset.status != "active" or asset.visibility != "public":
                    item.errors.append(f"Line {line}: {ref} is not an active public image.")
                    return None
                return asset.id
            try:
                path = package.resolve(ref, source)
            except ValidationError as exc:
                item.errors.append(f"Line {line}: {exc.message}")
                return None
            if path not in package.files or not path.lower().endswith(IMAGE_TYPES):
                item.errors.append(f'Line {line}: "{ref}" is not an image in the package.')
                return None
            if len(package.files[path]) > MAX_IMAGE_BYTES:
                item.errors.append(f'Line {line}: "{ref}" is larger than 10 MB.')
                return None
            return images.setdefault(path, TEMP + len(images) + 1)

        blocks: list[dict[str, Any]] = []
        if isinstance(meta.get("body"), list):
            blocks = list(meta["body"])
        else:
            conversion = md.to_blocks(str(body_md), resolve)
            item.errors += conversion.errors
            item.warnings += conversion.warnings
            blocks = conversion.blocks
            if conversion.h1:
                blocks.insert(0, {"type": "heading", "level": 2, "text": conversion.h1})
        for quote in as_list(meta.get("quotes")):
            if isinstance(quote, dict) and quote.get("text"):
                block = {"type": "quote", "text": str(quote["text"])}
                if quote.get("author"):
                    block["cite"] = str(quote["author"])
                else:
                    item.warnings.append("A quote has no author: check the attribution.")
                blocks.append(block)
        resources = as_list(meta.get("resources"))
        if resources:
            items = []
            for res in resources:
                if isinstance(res, dict) and res.get("title") and res.get("href"):
                    items.append(f"[{res['title']}]({res['href']})")
            if items:
                blocks.append({"type": "heading", "level": 2, "text": "Recommended resources"})
                blocks.append({"type": "list", "items": items, "ordered": False})
        for slug in as_list(meta.get("courses"))[:3]:
            course = db.session.scalar(select(Course).where(Course.slug == str(slug)))
            if course is None:
                item.warnings.append(f'Course "{slug}" was not found; skipped.')
                continue
            if course.status != "published":
                item.warnings.append(f'Course "{course.title}" is not published yet.')
            blocks.append(
                {
                    "type": "cta",
                    "title": course.title[:120],
                    "text": (course.summary or "")[:400] or None,
                    "button_label": "View the course",
                    "button_href": f"/courses/{course.slug}",
                }
            )
            if blocks[-1]["text"] is None:
                blocks[-1].pop("text")
        if meta.get("closing"):
            closing = md.to_blocks(str(meta["closing"]), resolve)
            item.errors += [f"Closing: {m}" for m in closing.errors]
            blocks += closing.blocks

        data: dict[str, Any] = {
            "name": str(meta.get("title") or meta.get("name") or meta.get("subject") or "").strip()[
                :160
            ],
            "subject": str(meta.get("subject") or "").strip(),
            "preheader": str(meta.get("preview_text") or meta.get("preheader") or "").strip(),
            "blocks": blocks,
        }
        if not data["name"]:
            item.errors.append("title (or subject) is required.")
        if not data["subject"]:
            item.warnings.append("No subject line yet: add one before approval.")
        article_ids = []
        for slug in as_list(meta.get("featured_articles"))[:6]:
            found = db.session.scalar(
                select(Article).where(Article.slug == str(slug), Article.content_type == "article")
            )
            if found is None:
                item.warnings.append(f'Article "{slug}" was not found; skipped.')
            else:
                if found.status != "published":
                    item.warnings.append(f'Article "{found.title}" is not published yet.')
                article_ids.append(found.id)
        data["article_ids"] = article_ids
        product_ids = []
        for slug in as_list(meta.get("products"))[:4]:
            found = db.session.scalar(select(Product).where(Product.slug == str(slug)))
            if found is None:
                item.warnings.append(f'Product "{slug}" was not found; skipped.')
            else:
                product_ids.append(found.id)
        data["product_ids"] = product_ids
        data["ctas"] = [c for c in as_list(meta.get("ctas"))[:3] if isinstance(c, dict)]

        # Validate with the newsletter editor's rules (package images: temporary ids).
        check = [b for b in blocks if not (b.get("type") == "image" and b["media_id"] >= TEMP)]
        try:
            validate_email_blocks(check)
            campaigns._ctas(data["ctas"])
            for field, limit in (("subject", 200), ("preheader", 200)):
                campaigns._plain(data[field], field, limit)
        except APIError as exc:
            item.errors += [f"Content: {m}" for m in _flatten(exc.details) or [exc.message]]
        bad = sorted({b.get("type") for b in blocks} - set(EMAIL_BLOCK_TYPES))
        if bad and not item.errors:
            item.errors.append("Not supported in email: " + ", ".join(str(b) for b in bad))
        item.title = data["name"]
        item.slug = ""
        item.summary = {
            "subject": data["subject"],
            "preheader": data["preheader"],
            "blocks": len(blocks),
            "featured_articles": len(article_ids),
            "products": len(product_ids),
            "images": len(images),
            "outline": [
                {"type": b.get("type"), "text": str(b.get("text") or b.get("title") or "")[:120]}
                for b in blocks[:60]
            ],
            "status": "draft",
            "sends": "never (draft only)",
        }
        item.data = {"payload": data, "images": images}
        return parsed

    def commit(self, package, parsed, actor, written) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for item in parsed.items:
            payload = dict(item.data["payload"])
            mapping: dict[int, int] = {}
            for path, temp in item.data["images"].items():
                asset, created = media_admin.upload(
                    package.files[path], posixpath.basename(path), {}, actor, written
                )
                mapping[temp] = asset.id
                if created:
                    records.append({"type": "media", "id": asset.id, "path": path})
            payload["blocks"] = [
                {**b, "media_id": mapping.get(b["media_id"], b["media_id"])}
                if b.get("type") == "image"
                else b
                for b in payload["blocks"]
            ]
            campaign = campaigns.create_campaign(payload, actor)
            records.append(
                {
                    "type": "newsletter",
                    "id": campaign.id,
                    "slug": "",
                    "title": campaign.name,
                    "stamp": campaign.lock_version,
                }
            )
        return records

    def undo_problem(self, record: dict[str, Any]) -> str | None:
        if record["type"] == "media":
            return None
        campaign = db.session.get(Campaign, record["id"])
        if campaign is None:
            return None
        if campaign.status != "draft" or campaign.queued_at or campaign.scheduled_at:
            return "it has been approved, scheduled or sent"
        if campaign.lock_version != record.get("stamp"):
            return "it has been edited since the import"
        return None

    def undo(self, record: dict[str, Any], actor: User):
        if record["type"] == "newsletter":
            campaign = db.session.get(Campaign, record["id"])
            if campaign is not None:
                audit_service.record(
                    "newsletter.deleted",
                    "campaign",
                    campaign.id,
                    actor=actor,
                    details={"reason": "import undone"},
                )
                db.session.delete(campaign)
                db.session.flush()
            return []
        asset = db.session.get(MediaAsset, record["id"])
        if asset is None or media_admin.usages_for(asset):
            return []
        return media_admin.delete(asset, actor)


register(NewsletterImporter())
