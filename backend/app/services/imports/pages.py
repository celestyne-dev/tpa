"""Page imports (``tpa.page/1``) into new draft pages of the page builder.

One page as Markdown with YAML front matter (or JSON). The body becomes a *Custom content*
(``rich_text``) section, front-matter ``faq`` a *FAQ* section, and ``sections`` (JSON) may
list other page-builder sections directly; every section is validated by the page builder
itself (``page_admin.create_page`` + ``save_draft``). The page is a draft with its own
revision history; publishing is explicit.

Only **new** pages are created. Addresses used by built-in pages (About, Contact, the legal
and policy pages…), system routes and existing pages are refused, so a live legal policy or
system page can never be replaced by an import.
"""

from __future__ import annotations

from typing import Any

from ...auth.permissions import Permission as P
from ...cms.templates import PAGE_TEMPLATES
from ...extensions import db
from ...models import Page, User
from ...utils.errors import APIError, ValidationError
from ...utils.validation import SLUG_RE, slugify
from .. import audit_service
from ..admin import page_admin
from . import markdown as md
from .articles import _flatten
from .engine import Item, Parsed, register
from .package import Package, as_list, load_json, split_front_matter

SCHEMA = "tpa.page/1"
BUILT_IN_SLUGS = frozenset(t["slug"] for t in PAGE_TEMPLATES.values() if t.get("slug"))


class PageImporter:
    kind = "page"
    label = "Pages"
    required_permissions = (P.PAGES_CREATE.value, P.PAGES_EDIT.value)
    undo_any_permission = P.PAGES_PUBLISH.value
    templates = [{"name": "page-example.md", "label": "Page (Markdown)"}]

    def check_slug(self, slug: str) -> str | None:
        if slug in BUILT_IN_SLUGS:
            return (
                f'"/{slug}" belongs to a built-in page (such as a legal or company page); '
                "create it from its template in Pages instead."
            )
        _, problems = page_admin.path_problems(slug, None)
        if problems:
            return " ".join(m for msgs in problems.values() for m in msgs)
        return None

    def parse(self, package: Package, actor: User) -> Parsed:
        parsed = Parsed()
        item = Item(index=0, type="page")
        parsed.items.append(item)
        docs = [p for p in package.files if p.lower().endswith((".md", ".markdown", ".json"))]
        if len(docs) != 1:
            item.errors.append("Import one page at a time (.md or .json).")
            return parsed
        source = item.source = docs[0]
        try:
            text = package.text(source)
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
        if meta.get("schema") not in (None, SCHEMA):
            item.errors.append(f"schema must be {SCHEMA}.")
        if meta.get("mode", "create") != "create":
            item.errors.append(
                "Only new pages can be imported; edit existing pages in the page builder "
                "(changes there are previewed and kept in the revision history)."
            )
        if meta.get("status") not in (None, "", "draft"):
            item.warnings.append("status was ignored: imported pages are drafts.")
        conversion = md.to_blocks(str(body_md or ""))
        item.errors += conversion.errors
        item.warnings += conversion.warnings
        title = str(meta.get("title") or conversion.h1 or "").strip()
        slug = str(meta.get("slug") or "").strip() or slugify(title)[:120].strip("-")
        item.title, item.slug = title, slug
        if not title:
            item.errors.append("title is required.")
        if not SLUG_RE.match(slug or "-"):
            item.errors.append("Slug: use lowercase letters, numbers and hyphens.")
        elif problem := self.check_slug(slug):
            item.errors.append(f"Slug: {problem}")
        sections: list[dict[str, Any]] = []
        for raw in as_list(meta.get("sections")):
            if isinstance(raw, dict):
                sections.append(raw)
        if conversion.blocks:
            sections.append(
                {
                    "section_type": "rich_text",
                    "variant": "narrow",
                    "content": {"body": conversion.blocks},
                }
            )
        faq = [q for q in as_list(meta.get("faq")) if isinstance(q, dict)]
        if faq:
            sections.append(
                {
                    "section_type": "faq",
                    "variant": "accordion",
                    "content": {
                        "heading": str(meta.get("faq_heading") or "Frequently asked questions"),
                        "items": [
                            {
                                "question": str(q.get("question") or ""),
                                "answer": str(q.get("answer") or ""),
                            }
                            for q in faq
                        ],
                    },
                }
            )
        if not sections:
            item.errors.append("The page has no content.")
        page_meta: dict[str, Any] = {}
        seo = meta.get("seo") if isinstance(meta.get("seo"), dict) else {}
        for key, field in (("title", "seo_title"), ("meta_description", "meta_description")):
            if seo.get(key):
                page_meta[field] = str(seo[key])
        social = meta.get("social") if isinstance(meta.get("social"), dict) else {}
        for key, field in (("title", "social_title"), ("description", "social_description")):
            if social.get(key):
                page_meta[field] = str(social[key])
        item.data = {"title": title, "sections": sections, "meta": page_meta}
        # Validate with the page builder in a savepoint (nothing kept).
        if not item.errors:
            savepoint = db.session.begin_nested()
            try:
                self._build(item, actor)
            except APIError as exc:
                item.errors += [m for m in _flatten(exc.details) or [exc.message]]
            finally:
                savepoint.rollback()
        item.summary = {
            "sections": [s.get("section_type") for s in sections],
            "blocks": len(conversion.blocks),
            "outline": [
                {"type": b.get("type"), "text": str(b.get("text") or "")[:120]}
                for b in conversion.blocks[:60]
            ],
            "status": "draft",
        }
        return parsed

    def _build(self, item: Item, actor: User) -> Page:
        page = page_admin.create_page(
            {"title": item.data["title"], "slug": item.slug, "template": "standard"}, actor
        )
        page_admin.save_draft(
            page,
            {
                "lock_version": page.lock_version,
                "page": item.data["meta"],
                "sections": item.data["sections"],
            },
            actor,
        )
        db.session.flush()
        return page

    def commit(self, package, parsed, actor, written) -> list[dict[str, Any]]:
        records = []
        for item in parsed.items:
            page = self._build(item, actor)
            records.append(
                {
                    "type": "page",
                    "id": page.id,
                    "slug": page.slug,
                    "title": page.title,
                    "stamp": page.lock_version,
                }
            )
        return records

    def undo_problem(self, record: dict[str, Any]) -> str | None:
        page = db.session.get(Page, record["id"])
        if page is None:
            return None
        if page.status != "draft" or page.first_published_at or page.scheduled_at:
            return "it has been published or scheduled"
        if page.lock_version != record.get("stamp"):
            return "it has been edited since the import"
        return None

    def undo(self, record: dict[str, Any], actor: User):
        page = db.session.get(Page, record["id"])
        if page is not None:
            audit_service.record(
                "page.deleted",
                "page",
                page.id,
                actor=actor,
                details={"title": page.title, "reason": "import undone"},
            )
            db.session.delete(page)
            db.session.flush()
        return []


register(PageImporter())
