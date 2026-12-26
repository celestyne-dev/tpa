"""Structured quote library imports (``tpa.quote-library/1``) and daily schedules
(``tpa.daily-schedule/1``).

This is a new, separate format: the existing ``tpa.quotes/1`` importer (rows → draft
quote collections with numbered lists) is unchanged and keeps its meaning.

**Quote library** — CSV, JSON, Markdown, or a ZIP with one of them plus images:

- one record per row/item: ``text`` (required), ``external_id``, ``content_type``,
  ``author``, ``author_designation``, ``attribution``, ``source``, ``source_url``,
  ``source_date``, ``language``, ``verification_status``, ``verification_notes``,
  ``rights_status``, ``categories`` / ``emotional_themes`` / ``affirmation_categories``
  (slugs or names, ``|``-separated in CSV), ``tags`` (existing tag names), ``reflection``,
  ``journal_prompt``, ``featured``, ``daily_eligible``, ``allow_social``,
  ``allow_downloads``, ``image_file`` (in the ZIP) or ``image`` (``media:<id>``),
  ``image_alt``, ``image_template`` (a preset key: graphics are generated after import for
  quotes whose rights and approval already allow it; others in Image Studio later),
  ``daily_date`` (+ ``daily_kind``), ``collection`` / ``collection_slug`` (a new draft
  collection in this package), ``collection_link`` (an existing collection),
  ``review_note``;
- JSON may also hold ``collections``: ``[{title, slug, excerpt, intro, items | body}]``
  (``body`` is the complete export format, round-tripped exactly).

Rules: everything is created as a **draft** awaiting review (statuses and publication
dates in files are ignored); existing records are never changed — an exact duplicate or
a known ``external_id`` reuses the existing quote (or, with ``on_duplicate: create``,
creates a new draft anyway); near-duplicates are warnings; authors and sources are never
invented; "public domain (verified)" is only accepted with a verified attribution;
missing categories are reported, never created. Undo removes the drafts it created as
long as nobody has edited or published them.

**Daily schedule** — CSV (``date,kind,quote,note``) or JSON
``{"schema": "tpa.daily-schedule/1", "entries": [...]}``; ``quote`` is ``ext:<external
id>``, a slug or ``id:<n>``. Existing dates are not replaced unless ``replace: true``.
"""

from __future__ import annotations

import csv
import io
import posixpath
import re
from datetime import date
from typing import Any

from sqlalchemy import select

from ...auth.permissions import Permission as P
from ...extensions import db
from ...models import Article, CollectionQuote, DailyQuote, MediaAsset, Quote, QuoteTerm, Tag, User
from ...utils.errors import APIError, ValidationError
from .. import audit_service
from ..admin import media_admin
from ..quotes import library
from ..quotes import text as qtext
from .engine import Item, Parsed, register
from .package import MAX_IMAGE_BYTES, Package, as_list, load_json, split_front_matter

SCHEMA = "tpa.quote-library/1"
DAILY_SCHEMA = "tpa.daily-schedule/1"
MAX_ITEMS = 2000
IMAGE_TYPES = (".jpg", ".jpeg", ".png", ".webp")
TERM_FIELDS = {
    "categories": "category",
    "emotional_themes": "emotion",
    "affirmation_categories": "affirmation",
}
FIELD_MAP = {
    "text": "text",
    "title": "title",
    "content_type": "content_type",
    "language": "language",
    "author": "author_name",
    "author_designation": "author_designation",
    "attribution": "attribution",
    "source": "source_title",
    "source_url": "source_url",
    "source_date": "source_date",
    "verification_status": "verification_status",
    "verification_notes": "verification_notes",
    "rights_status": "rights_status",
    "reflection": "reflection",
    "journal_prompt": "journal_prompt",
    "featured": "is_featured",
    "daily_eligible": "daily_eligible",
    "allow_social": "allow_social",
    "allow_downloads": "allow_downloads",
    "image_alt": "image_alt",
    "external_id": "external_id",
}
BOOL_FIELDS = {"featured", "daily_eligible", "allow_social", "allow_downloads", "highlight"}
KNOWN = (
    set(FIELD_MAP)
    | set(TERM_FIELDS)
    | {
        "tags",
        "image_file",
        "image",
        "image_template",
        "daily_date",
        "daily_kind",
        "collection",
        "collection_slug",
        "collection_link",
        "review_note",
        "status",
        "published_at",
        "slug",
        "highlight",
        "verification_notes",
    }
)
IGNORED = ("status", "published_at", "slug")


def _bool(value: Any) -> bool | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "y")


def _split(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return [v.strip() for v in re.split(r"[|;]", str(value or "")) if v.strip()]


def _term_lookup() -> dict[tuple[str, str], int]:
    table: dict[tuple[str, str], int] = {}
    for t in db.session.scalars(select(QuoteTerm).where(QuoteTerm.status == "active")):
        table[(t.kind, t.slug)] = t.id
        table[(t.kind, qtext.normalise(t.name))] = t.id
    return table


def _md_items(text: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Markdown → (front matter, body plan). Numbered lines are quotes ("text — author,
    source"); ``## headings`` start groups; paragraphs are reflections; images allowed."""
    meta, body = split_front_matter(text)
    plan: list[dict[str, Any]] = []
    paragraph: list[str] = []

    def flush():
        if paragraph:
            plan.append({"type": "paragraph", "text": " ".join(paragraph).strip()})
            paragraph.clear()

    from ..quotes.collections import _split as split_attr

    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            flush()
            continue
        if m := re.match(r"^(#{2,4})\s+(.+)$", line):
            flush()
            plan.append({"type": "heading", "level": len(m[1]), "text": m[2].strip()})
        elif m := re.match(r"^\d+[.)]\s+(.+)$", line):
            flush()
            q_text, author, source = split_attr(m[1])
            item = {"text": q_text}
            if author:
                item["author"] = author
            if source:
                item["source"] = source
            plan.append({"type": "quote", "item": item})
        elif m := re.match(r"^!\[([^\]]*)\]\(([^)\s]+)\)$", line):
            flush()
            plan.append({"type": "image", "alt": m[1], "file": m[2]})
        elif line.startswith("# "):
            continue
        else:
            paragraph.append(line)
    flush()
    return meta, plan


class QuoteLibraryImporter:
    kind = "quote_library"
    label = "Quote library (quotes and affirmations)"
    required_permissions = (P.ARTICLES_CREATE.value,)
    undo_any_permission = P.ARTICLES_EDIT_ANY.value
    templates = [
        {"name": "quote-library-quotes.csv", "label": "Individual quotes (CSV)"},
        {"name": "quote-library-quotes.json", "label": "Individual quotes (JSON)"},
        {"name": "quote-library-collection.md", "label": "Quote collection (Markdown)"},
        {"name": "quote-library-collection.zip", "label": "Complete collection package (ZIP)"},
        {"name": "quote-library-affirmations.csv", "label": "Affirmations (CSV)"},
        {"name": "quote-library-affirmations.json", "label": "Affirmations (JSON)"},
        {
            "name": "quote-library-emotion-collection.json",
            "label": "Emotion-based collection (JSON)",
        },
        {"name": "quote-library-tpa-originals.json", "label": "Original TPA quotes (JSON)"},
        {"name": "quote-images-bulk.csv", "label": "Quote image bulk-generation package (CSV)"},
    ]

    def check_slug(self, slug: str) -> str | None:
        if db.session.scalar(select(Article.id).where(Article.slug == slug)):
            return f'"{slug}" is already used by an article or collection.'
        from ..quotes.terms import RESERVED

        if slug in RESERVED:
            return f'"{slug}" is used by the site.'
        return None

    # ---- parsing ---------------------------------------------------------------------

    def _load(
        self, package: Package
    ) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], str]:
        docs = [
            p for p in package.files if p.lower().endswith((".csv", ".json", ".md", ".markdown"))
        ]
        if len(docs) != 1:
            raise ValidationError(
                "A quote library package holds exactly one .csv, .json or .md file."
            )
        source = docs[0]
        text = package.text(source)
        if source.lower().endswith(".csv"):
            reader = csv.DictReader(io.StringIO(text))
            if not reader.fieldnames or "text" not in [
                h.strip().lower() for h in reader.fieldnames
            ]:
                raise ValidationError("The CSV needs a header row with a text column.")
            rows = []
            for n, row in enumerate(reader):
                if n >= MAX_ITEMS:
                    raise ValidationError(f"At most {MAX_ITEMS} rows per import.")
                clean = {
                    (k or "").strip().lower(): (v or "").strip()
                    for k, v in row.items()
                    if k and not isinstance(v, list)
                }
                if any(clean.values()):
                    rows.append(clean)
            return {}, rows, [], source
        if source.lower().endswith(".json"):
            data = load_json(text, source)
            if isinstance(data, list):
                return {}, data, [], source
            if not isinstance(data, dict):
                raise ValidationError("The JSON must be an object.")
            if data.get("schema") != SCHEMA:
                raise ValidationError(f"schema must be {SCHEMA}.")
            items = as_list(data.get("items"))
            collections = as_list(data.get("collections"))
            if (
                len(items)
                + sum(len(as_list(c.get("items"))) for c in collections if isinstance(c, dict))
                > MAX_ITEMS
            ):
                raise ValidationError(f"At most {MAX_ITEMS} quotes per import.")
            return data, items, collections, source
        meta, plan = _md_items(text)
        if meta.get("schema") != SCHEMA:
            raise ValidationError(f"Add schema: {SCHEMA} to the front matter.")
        collection = {
            "title": meta.get("title") or meta.get("collection"),
            "slug": meta.get("slug"),
            "excerpt": meta.get("excerpt"),
            "plan": plan,
        }
        return meta, [], [collection], source

    def parse(self, package: Package, actor: User) -> Parsed:
        parsed = Parsed()
        try:
            meta, rows, collections, source = self._load(package)
        except ValidationError as exc:
            parsed.errors.append(exc.message)
            return parsed
        kind = (
            meta.get("kind")
            if meta.get("kind") in ("quotes", "affirmations", "collection")
            else "quotes"
        )
        on_duplicate = meta.get("on_duplicate", "reuse")
        if on_duplicate not in ("reuse", "create"):
            parsed.errors.append("on_duplicate must be reuse or create.")
        defaults = meta.get("defaults") if isinstance(meta.get("defaults"), dict) else {}
        terms = _term_lookup()
        tags = {t.name.lower(): t.id for t in db.session.scalars(select(Tag))}
        state = {
            "seen": {},
            "images": {},
            "terms": terms,
            "tags": tags,
            "on_duplicate": on_duplicate,
        }
        index = 0
        groups: dict[str, dict[str, Any]] = {}
        for raw in rows:
            item = self._quote_item(
                package,
                {**defaults, **raw} if isinstance(raw, dict) else raw,
                index,
                kind,
                source,
                state,
            )
            parsed.items.append(item)
            index += 1
            ref = (
                (raw.get("collection_slug") or raw.get("collection"))
                if isinstance(raw, dict)
                else None
            )
            if ref:
                g = groups.setdefault(
                    str(ref),
                    {
                        "title": raw.get("collection") or ref,
                        "slug": raw.get("collection_slug") or "",
                        "members": [],
                    },
                )
                g["members"].append(item.index)
        for col in collections:
            if not isinstance(col, dict):
                parsed.errors.append("Each collection must be an object.")
                continue
            members, layout = [], []
            if col.get("plan") is not None:
                source_plan = col["plan"]
            elif col.get("body") is not None:
                source_plan = []
                for block in as_list(col["body"]):
                    if isinstance(block, dict) and block.get("type") == "quote_list":
                        for q in as_list(block.get("items")):
                            source_plan.append(
                                {
                                    "type": "quote",
                                    "item": q,
                                    "highlight": bool(q.get("highlight"))
                                    if isinstance(q, dict)
                                    else False,
                                }
                            )
                        source_plan.append({"type": "break"})
                    else:
                        source_plan.append({"type": "block", "block": block})
            else:
                intro = (
                    [{"type": "paragraph", "text": str(col["intro"])}] if col.get("intro") else []
                )
                source_plan = intro + [
                    {"type": "quote", "item": q} for q in as_list(col.get("items"))
                ]
            for step in source_plan:
                if step["type"] == "quote":
                    raw = step["item"]
                    item = self._quote_item(
                        package,
                        {**defaults, **raw} if isinstance(raw, dict) else raw,
                        index,
                        kind,
                        source,
                        state,
                    )
                    parsed.items.append(item)
                    members.append(item.index)
                    layout.append(
                        {
                            "type": "quote",
                            "index": item.index,
                            "highlight": step.get("highlight", False),
                        }
                    )
                    index += 1
                else:
                    layout.append(step)
            groups[f"__col{len(groups)}"] = {
                "title": col.get("title"),
                "slug": col.get("slug") or "",
                "excerpt": col.get("excerpt") or "",
                "seo_title": col.get("seo_title"),
                "meta_description": col.get("meta_description"),
                "members": members,
                "layout": layout,
            }
        for g in groups.values():
            parsed.items.append(self._collection_item(package, g, index, source, state))
            index += 1
        # Items with problems first, so they are visible in the preview.
        parsed.items.sort(key=lambda i: (not i.errors, i.index))
        return parsed

    def _quote_item(self, package, raw, index, kind, source, state) -> Item:
        item = Item(index=index, type="quote", source=source)
        if not isinstance(raw, dict):
            item.errors.append("Each quote must be a set of named fields.")
            return item
        where = f"Quote {index + 1}"
        unknown = sorted(set(raw) - KNOWN - {"schema"})
        if unknown:
            item.warnings.append("Ignored unknown fields: " + ", ".join(unknown))
        for ignored in IGNORED:
            if raw.get(ignored):
                item.warnings.append(f"{ignored} was ignored: imports are drafts for review.")
        payload: dict[str, Any] = {}
        for src, dst in FIELD_MAP.items():
            if src in raw and raw[src] not in (None, ""):
                value = raw[src]
                payload[dst] = (
                    _bool(value)
                    if src in BOOL_FIELDS
                    else (str(value) if not isinstance(value, str) else value)
                )
        if (payload.get("author_name") or "").strip().lower() == library.TPA_NAME.lower():
            payload.pop("author_name")
            payload.setdefault("content_type", "tpa_original")
        if "content_type" not in payload:
            payload["content_type"] = (
                "affirmation"
                if kind == "affirmations"
                else ("attributed" if payload.get("author_name") else "message")
            )
        if (
            payload.get("rights_status") == "public_domain_verified"
            and payload.get("verification_status") != "verified"
        ):
            payload["rights_status"] = "not_established"
            item.warnings.append(
                "“Public domain (verified)” needs a verified attribution: rights left "
                "as not established."
            )
        if raw.get("review_note"):
            payload["editorial_notes"] = (
                str(payload.get("editorial_notes") or "") + "\n" + str(raw["review_note"])
            ).strip()
        if raw.get("verification_notes"):
            payload["verification_notes"] = str(raw["verification_notes"])
        term_ids = []
        for field, term_kind in TERM_FIELDS.items():
            for ref in _split(raw.get(field)):
                tid = state["terms"].get((term_kind, ref)) or state["terms"].get(
                    (term_kind, qtext.normalise(ref))
                )
                if tid:
                    term_ids.append(tid)
                else:
                    item.warnings.append(
                        f'{where}: {field.replace("_", " ")} "{ref}" doesn\'t exist; '
                        f"skipped (create it in Quotes Studio first)."
                    )
        if term_ids:
            payload["term_ids"] = list(dict.fromkeys(term_ids))
        tag_ids = []
        for name in _split(raw.get("tags")):
            if tid := state["tags"].get(name.lower()):
                tag_ids.append(tid)
            else:
                item.warnings.append(f'{where}: tag "{name}" doesn\'t exist; skipped.')
        if tag_ids:
            payload["tag_ids"] = tag_ids
        # Dry-run validation through the real rules (nothing is written).
        try:
            cleaned, warnings = library.clean(
                {k: v for k, v in payload.items() if k not in ("term_ids", "tag_ids")}
            )
            item.warnings += warnings
        except ValidationError as exc:
            details = exc.details or {}
            item.errors += [f"{where}: {k}: {'; '.join(v)}" for k, v in details.items()] or [
                f"{where}: {exc.message}"
            ]
            cleaned = {}
        text = str(payload.get("text") or "")
        item.title = text[:80]
        if text:
            fp = qtext.fingerprint(text)
            if fp in state["seen"]:
                item.warnings.append(
                    f"{where}: repeats quote {state['seen'][fp] + 1} of this file; "
                    f"only one record is used."
                )
                item.data["same_as"] = state["seen"][fp]
            state["seen"].setdefault(fp, index)
            existing = None
            if payload.get("external_id"):
                existing = db.session.scalar(
                    select(Quote).where(Quote.external_id == payload["external_id"])
                )
                if existing is not None:
                    item.warnings.append(
                        f"{where}: external_id {payload['external_id']} already "
                        f"exists: the existing quote is used, not changed."
                    )
            if existing is None:
                existing = db.session.scalar(
                    select(Quote)
                    .where(Quote.fingerprint == fp)
                    .order_by(Quote.verification_status != "verified", Quote.id)
                )
                if existing is not None:
                    if state["on_duplicate"] == "reuse":
                        item.warnings.append(
                            f"{where}: already in the library (quote {existing.id}, "
                            f"{existing.status}); the existing record is used."
                        )
                    else:
                        item.warnings.append(
                            f"{where}: duplicates quote {existing.id}; a new draft "
                            f"will be created (on_duplicate: create)."
                        )
                        existing = None
                elif near := library.near_duplicates(text, limit=1):
                    item.warnings.append(
                        f"{where}: similar to quote {near[0][0].id} "
                        f"(“{near[0][0].text[:60]}”); check it isn't a duplicate."
                    )
            if existing is not None:
                item.data["existing_id"] = existing.id
            if (
                cleaned.get("author_designation") != "tpa"
                and not payload.get("author_name")
                and payload.get("content_type") == "attributed"
            ):
                item.warnings.append(
                    f"{where}: no author: it will show as “Author unknown” until reviewed."
                )
            if (
                cleaned.get("author_designation") != "tpa"
                and cleaned.get("verification_status", "unverified") == "unverified"
            ):
                item.warnings.append(
                    f"{where}: attribution not verified yet (review before publishing)."
                )
            if (
                cleaned.get("rights_status", payload.get("rights_status", "not_established"))
                == "not_established"
                and cleaned.get("author_designation") != "tpa"
            ):
                item.warnings.append(f"{where}: usage rights not established yet.")
        image_ref = raw.get("image_file") or raw.get("image")
        if image_ref:
            item.data["image"] = self._image(package, str(image_ref), where, item, state, source)
            if not raw.get("image_alt"):
                item.warnings.append(f"{where}: the image has no alt text.")
        if raw.get("image_template"):
            from ..quotes.images import presets

            if str(raw["image_template"]) in presets.PRESETS:
                item.data["image_template"] = str(raw["image_template"])
            else:
                item.errors.append(f"{where}: unknown image_template {raw['image_template']}.")
        if raw.get("daily_date"):
            try:
                day = date.fromisoformat(str(raw["daily_date"]))
                dkind = raw.get("daily_kind") or (
                    "affirmation" if payload.get("content_type") == "affirmation" else "quote"
                )
                if dkind not in ("quote", "affirmation"):
                    raise ValueError
                taken = db.session.scalar(
                    select(DailyQuote.id).where(DailyQuote.kind == dkind, DailyQuote.day == day)
                )
                if taken:
                    item.warnings.append(
                        f"{where}: {day} already has a {dkind} of the day; not replaced."
                    )
                else:
                    item.data["daily"] = (dkind, day.isoformat())
            except ValueError:
                item.errors.append(
                    f"{where}: daily_date must be YYYY-MM-DD (and daily_kind quote or affirmation)."
                )
        if raw.get("collection_link"):
            coll = db.session.scalar(
                select(Article).where(
                    Article.slug == str(raw["collection_link"]), Article.content_type == "quotes"
                )
            )
            if coll is None:
                item.warnings.append(
                    f"{where}: collection {raw['collection_link']} not found; not linked."
                )
            else:
                item.data["link_collection"] = coll.id
        item.summary = {
            "text": text[:200],
            "attribution": payload.get("author_name")
            or (
                "Think Positive Always"
                if cleaned.get("author_designation") == "tpa"
                else "Author unknown"
            ),
            "content_type": payload.get("content_type"),
            "verification_status": cleaned.get("verification_status", "unverified"),
            "rights_status": cleaned.get("rights_status", "not_established"),
            "categories": len(term_ids),
            "action": "reuse existing" if item.data.get("existing_id") else "create draft",
            "existing_id": item.data.get("existing_id"),
            "image": bool(image_ref),
            "daily": item.data.get("daily"),
            "status": "draft",
        }
        item.data["payload"] = payload
        return item

    def _image(self, package, ref, where, item, state, source):
        if ref.startswith("media:"):
            raw = ref[6:]
            asset = db.session.get(MediaAsset, int(raw)) if raw.isdigit() else None
            if asset is None or asset.status != "active" or asset.visibility != "public":
                item.errors.append(f"{where}: {ref} is not an active public image.")
                return None
            return {"media_id": asset.id}
        if package.format != "zip":
            item.errors.append(f"{where}: image files need a ZIP package (or media:<id>).")
            return None
        try:
            found = package.resolve(ref, source)
        except ValidationError as exc:
            item.errors.append(f"{where}: {exc.message}")
            return None
        if found not in package.files or not found.lower().endswith(IMAGE_TYPES):
            item.errors.append(f'{where}: "{ref}" is not an image in the package.')
            return None
        if len(package.files[found]) > MAX_IMAGE_BYTES:
            item.errors.append(f'{where}: "{ref}" is larger than 10 MB.')
            return None
        from ...media import processing

        try:
            processing.open_validated(
                package.files[found],
                max_bytes=MAX_IMAGE_BYTES,
                max_pixels=50_000_000,
                max_dimension=12_000,
            )
        except processing.ImageRejected as exc:
            item.errors.append(f'{where}: "{ref}": {exc}')
            return None
        return {"path": found}

    def _collection_item(self, package, group, index, source, state) -> Item:
        from ...utils.validation import SLUG_RE, slugify

        item = Item(index=index, type="collection", source=source)
        title = str(group.get("title") or "").strip()[:200]
        if not title:
            item.errors.append("Each collection needs a title.")
        slug = str(group.get("slug") or "").strip() or slugify(title)[:200]
        item.title, item.slug = title, slug
        if not SLUG_RE.match(slug or "-"):
            item.errors.append("Slug: use lowercase letters, numbers and hyphens.")
        elif problem := self.check_slug(slug):
            item.errors.append(
                f"Slug: {problem} Existing collections are never changed by imports."
            )
        layout = group.get("layout") or [{"type": "quote", "index": i} for i in group["members"]]
        blocks_preview = []
        for step in layout:
            if step["type"] == "block":
                from ..courses.content import validate_editorial_blocks

                block = step["block"]
                if (
                    isinstance(block, dict)
                    and block.get("type") == "image"
                    and block.get("image_file")
                ):
                    # Same site: the exported media id still exists → reuse it.
                    ref = str(block["image_file"])
                    if package.format != "zip" and isinstance(block.get("media_id"), int):
                        ref = f"media:{block['media_id']}"
                    img = self._image(package, ref, "Collection image", item, state, source)
                    step["image"] = img
                    blocks_preview.append("image")
                    continue
                try:
                    validate_editorial_blocks([block])
                    blocks_preview.append(block.get("type"))
                except APIError as exc:
                    item.errors.append(f"Collection block: {exc.message}")
            elif step["type"] == "image":
                step["image"] = self._image(
                    package, step["file"], "Collection image", item, state, source
                )
                blocks_preview.append("image")
            elif step["type"] in ("paragraph", "heading"):
                blocks_preview.append(step["type"])
        item.summary = {
            "quotes": len(group["members"]),
            "blocks": blocks_preview[:60],
            "status": "draft",
            "indexing": "off until reviewed",
        }
        item.data = {"group": group, "layout": layout}
        return item

    # ---- commit ----------------------------------------------------------------------

    def _upload(self, package, image, actor, written, records, cache):
        if not image:
            return None
        if image.get("media_id"):
            return image["media_id"]
        path = image["path"]
        if path in cache:
            return cache[path]
        asset, created = media_admin.upload(
            package.files[path], posixpath.basename(path), {"category": "quotes"}, actor, written
        )
        if created:
            records.append({"type": "media", "id": asset.id, "path": path})
        cache[path] = asset.id
        return asset.id

    def commit(self, package, parsed, actor, written) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        ids: dict[int, int] = {}
        cache: dict[str, int] = {}
        images_to_render: dict[str, list[int]] = {}
        quotes = [i for i in parsed.items if i.type == "quote"]
        for item in sorted(quotes, key=lambda i: i.index):
            if "same_as" in item.data and item.data["same_as"] in ids:
                ids[item.index] = ids[item.data["same_as"]]
                continue
            if item.data.get("existing_id"):
                ids[item.index] = item.data["existing_id"]
                quote = db.session.get(Quote, item.data["existing_id"])
            else:
                payload = dict(item.data["payload"])
                media_id = self._upload(
                    package, item.data.get("image"), actor, written, records, cache
                )
                if media_id:
                    payload["image_id"] = media_id
                quote = library.create(payload, actor, note="Imported")
                ids[item.index] = quote.id
                records.append(
                    {
                        "type": "quote",
                        "id": quote.id,
                        "slug": quote.slug,
                        "title": quote.text[:80],
                        "stamp": quote.lock_version,
                    }
                )
            if item.data.get("daily"):
                dkind, day = item.data["daily"]
                if not db.session.scalar(
                    select(DailyQuote.id).where(
                        DailyQuote.kind == dkind, DailyQuote.day == date.fromisoformat(day)
                    )
                ):
                    entry = DailyQuote(
                        kind=dkind,
                        day=date.fromisoformat(day),
                        quote_id=quote.id,
                        created_by_id=actor.id,
                        note="Imported",
                    )
                    db.session.add(entry)
                    db.session.flush()
                    records.append({"type": "daily", "id": entry.id})
            if item.data.get("link_collection"):
                cid = item.data["link_collection"]
                if not db.session.scalar(
                    select(CollectionQuote.id).where(
                        CollectionQuote.collection_id == cid, CollectionQuote.quote_id == quote.id
                    )
                ):
                    link = CollectionQuote(collection_id=cid, quote_id=quote.id, source="extracted")
                    db.session.add(link)
                    db.session.flush()
                    records.append({"type": "collection_link", "id": link.id})
            if item.data.get("image_template"):
                images_to_render.setdefault(item.data["image_template"], []).append(quote.id)
        for item in (i for i in parsed.items if i.type == "collection"):
            body: list[dict[str, Any]] = []
            current: list[dict[str, Any]] = []

            def flush(body=body, current=current):
                if current:
                    body.append({"type": "quote_list", "items": list(current)})
                    current.clear()

            seen_in_collection = set()
            for step in item.data["layout"]:
                if step["type"] == "quote":
                    qid = ids.get(step["index"])
                    if qid and qid not in seen_in_collection:
                        seen_in_collection.add(qid)
                        current.append({"quote_id": qid, "highlight": bool(step.get("highlight"))})
                    continue
                if step["type"] == "break":
                    flush()
                    continue
                flush()
                if step["type"] in ("paragraph", "heading"):
                    block = {
                        "type": step["type"],
                        "text": step["text"][: 5000 if step["type"] == "paragraph" else 200],
                    }
                    if step["type"] == "heading":
                        block["level"] = min(4, max(2, step.get("level", 2)))
                    body.append(block)
                elif step["type"] == "image" or (step["type"] == "block" and step.get("image")):
                    media_id = self._upload(
                        package, step.get("image"), actor, written, records, cache
                    )
                    if media_id:
                        src = step.get("block") or {}
                        block = {
                            "type": "image",
                            "media_id": media_id,
                            "align": src.get("align", "center"),
                        }
                        if step.get("alt") or src.get("alt"):
                            block["alt"] = (step.get("alt") or src.get("alt"))[:300]
                        body.append(block)
                elif step["type"] == "block":
                    body.append(step["block"])
            flush()
            from ..admin.article_admin import create_article

            group = item.data["group"]
            data = {
                "content_type": "quotes",
                "title": item.title,
                "slug": item.slug,
                "body": body,
                "excerpt": str(group.get("excerpt") or "")[:500],
            }
            for key in ("seo_title", "meta_description"):
                if group.get(key):
                    data[key] = group[key]
            article = create_article(data, actor)
            records.append(
                {
                    "type": "article",
                    "id": article.id,
                    "slug": article.slug,
                    "title": article.title,
                    "stamp": article.lock_version,
                }
            )
        if images_to_render:
            from ...utils.errors import ForbiddenError
            from ..quotes.images import jobs

            for preset_key, all_ids in images_to_render.items():
                # Only quotes whose rights and review already allow distribution (new
                # drafts don't): the others get graphics in Image Studio after approval.
                qids = [i for i in all_ids if jobs.may_render(db.session.get(Quote, i))]
                if not qids:
                    continue
                try:
                    with db.session.begin_nested():
                        job = jobs.create_job(
                            {
                                "quote_ids": qids[: jobs.MAX_QUOTES],
                                "template": f"preset:{preset_key}",
                                "sizes": ["portrait"],
                                "format": "png",
                                "save_to_library": True,
                            },
                            actor,
                        )
                    records.append({"type": "image_job", "id": job.id})
                except (ForbiddenError, ValidationError):
                    continue  # graphics can be generated later in Image Studio
        return records

    def undo_problem(self, record: dict[str, Any]) -> str | None:
        kind = record["type"]
        if kind in ("media", "daily", "collection_link", "image_job"):
            return None
        if kind == "quote":
            quote = db.session.get(Quote, record["id"])
            if quote is None:
                return None
            if quote.first_published_at or quote.status not in ("draft", "in_review"):
                return "it has been published or scheduled"
            if quote.lock_version != record.get("stamp"):
                return "it has been edited since the import"
            return None
        article = db.session.get(Article, record["id"])
        if article is None:
            return None
        if article.status != "draft" or article.first_published_at:
            return "it has been published or scheduled"
        if article.lock_version != record.get("stamp"):
            return "it has been edited since the import"
        return None

    def undo(self, record: dict[str, Any], actor: User):
        kind = record["type"]
        if kind == "daily":
            row = db.session.get(DailyQuote, record["id"])
            if row is not None:
                db.session.delete(row)
            return []
        if kind == "collection_link":
            row = db.session.get(CollectionQuote, record["id"])
            if row is not None:
                db.session.delete(row)
            return []
        if kind == "image_job":
            return []  # generated graphics stay in the Media Library (delete them there)
        if kind == "article":
            article = db.session.get(Article, record["id"])
            if article is not None:
                db.session.execute(
                    CollectionQuote.__table__.delete().where(
                        CollectionQuote.collection_id == article.id
                    )
                )
                audit_service.record(
                    "article.deleted",
                    "article",
                    article.id,
                    actor=actor,
                    details={"reason": "import undone"},
                )
                db.session.delete(article)
                db.session.flush()
            return []
        if kind == "quote":
            quote = db.session.get(Quote, record["id"])
            if quote is not None:
                db.session.execute(
                    DailyQuote.__table__.delete().where(DailyQuote.quote_id == quote.id)
                )
                db.session.execute(
                    CollectionQuote.__table__.delete().where(CollectionQuote.quote_id == quote.id)
                )
                audit_service.record(
                    "quote.deleted",
                    "quote",
                    quote.id,
                    actor=actor,
                    details={"reason": "import undone"},
                )
                db.session.delete(quote)
                db.session.flush()
            return []
        asset = db.session.get(MediaAsset, record["id"])
        if asset is None or media_admin.usages_for(asset):
            return []
        return media_admin.delete(asset, actor)


class DailyScheduleImporter:
    kind = "daily_schedule"
    label = "Quote / Affirmation of the Day schedule"
    required_permissions = (P.ARTICLES_PUBLISH.value,)
    undo_any_permission = P.ARTICLES_PUBLISH.value
    templates = [
        {"name": "daily-quote-schedule-2027-01.csv", "label": "Monthly Quote of the Day (CSV)"},
        {
            "name": "daily-affirmation-schedule-2027-01.json",
            "label": "Monthly Affirmation of the Day (JSON)",
        },
    ]

    def check_slug(self, slug: str) -> str | None:
        return None

    def parse(self, package: Package, actor: User) -> Parsed:
        parsed = Parsed()
        docs = [p for p in package.files if p.lower().endswith((".csv", ".json"))]
        if len(docs) != 1:
            parsed.errors.append("Upload one .csv or .json schedule.")
            return parsed
        source = docs[0]
        text = package.text(source)
        replace = False
        try:
            if source.lower().endswith(".csv"):
                entries = [
                    {(k or "").strip().lower(): (v or "").strip() for k, v in r.items() if k}
                    for r in csv.DictReader(io.StringIO(text))
                ]
            else:
                data = load_json(text, source)
                if not isinstance(data, dict) or data.get("schema") != DAILY_SCHEMA:
                    raise ValidationError(f"schema must be {DAILY_SCHEMA}.")
                entries = as_list(data.get("entries"))
                replace = data.get("replace") is True
        except ValidationError as exc:
            parsed.errors.append(exc.message)
            return parsed
        if len(entries) > 800:
            parsed.errors.append("At most 800 entries per schedule.")
            return parsed
        from ..quotes import daily

        seen = set()
        for n, e in enumerate(entries):
            item = Item(index=n, type="daily", source=source)
            parsed.items.append(item)
            if not isinstance(e, dict):
                item.errors.append("Each entry needs date, kind and quote.")
                continue
            try:
                day = date.fromisoformat(str(e.get("date")))
            except ValueError:
                item.errors.append(f"Entry {n + 1}: date must be YYYY-MM-DD.")
                continue
            kind = e.get("kind") or "quote"
            if kind not in ("quote", "affirmation"):
                item.errors.append(f"Entry {n + 1}: kind must be quote or affirmation.")
                continue
            if (kind, day) in seen:
                item.errors.append(f"Entry {n + 1}: {day} is listed twice.")
                continue
            seen.add((kind, day))
            quote = library.find(str(e.get("quote") or ""))
            if quote is None:
                item.errors.append(
                    f'Entry {n + 1}: quote "{e.get("quote")}" not found (use ext:<id>, '
                    f"a slug or id:<n>)."
                )
                continue
            try:
                daily.check_quote(kind, quote)
            except ValidationError as exc:
                item.errors.append(f"Entry {n + 1}: {exc.message}")
                continue
            if quote.status != "published":
                item.warnings.append(
                    f"Entry {n + 1}: the quote is {quote.status}; the fallback shows "
                    f"until it is published."
                )
            existing = db.session.scalar(
                select(DailyQuote).where(DailyQuote.kind == kind, DailyQuote.day == day)
            )
            action = "create"
            if existing is not None:
                if existing.quote_id == quote.id:
                    action = "unchanged"
                elif replace:
                    action = "replace"
                    item.warnings.append(
                        f"Entry {n + 1}: replaces the item already scheduled on {day}."
                    )
                else:
                    item.warnings.append(
                        f"Entry {n + 1}: {day} is already scheduled; kept (set "
                        f"replace: true to replace)."
                    )
                    action = "keep"
            item.title = f"{day} · {kind}"
            item.summary = {
                "date": day.isoformat(),
                "kind": kind,
                "quote": quote.text[:120],
                "action": action,
            }
            item.data = {
                "day": day.isoformat(),
                "kind": kind,
                "quote_id": quote.id,
                "action": action,
                "note": str(e.get("note") or "")[:300],
                "previous": existing.quote_id if existing else None,
            }
        return parsed

    def commit(self, package, parsed, actor, written) -> list[dict[str, Any]]:
        records = []
        for item in parsed.items:
            d = item.data
            if d["action"] in ("keep", "unchanged"):
                continue
            day = date.fromisoformat(d["day"])
            existing = db.session.scalar(
                select(DailyQuote).where(DailyQuote.kind == d["kind"], DailyQuote.day == day)
            )
            if existing is not None:
                existing.quote_id = d["quote_id"]
                existing.note = d["note"]
                records.append(
                    {
                        "type": "daily_replaced",
                        "id": existing.id,
                        "previous": d["previous"],
                        "stamp": d["quote_id"],
                    }
                )
            else:
                entry = DailyQuote(
                    kind=d["kind"],
                    day=day,
                    quote_id=d["quote_id"],
                    note=d["note"],
                    created_by_id=actor.id,
                )
                db.session.add(entry)
                db.session.flush()
                records.append({"type": "daily", "id": entry.id, "stamp": d["quote_id"]})
        from ..publication_service import record_public_change

        record_public_change("daily_quote", None, "daily_schedule_imported", actor)
        return records

    def undo_problem(self, record: dict[str, Any]) -> str | None:
        row = db.session.get(DailyQuote, record["id"])
        if row is not None and row.quote_id != record.get("stamp"):
            return "it was changed after the import"
        return None

    def undo(self, record: dict[str, Any], actor: User):
        row = db.session.get(DailyQuote, record["id"])
        if row is None:
            return []
        if record["type"] == "daily_replaced" and record.get("previous"):
            row.quote_id = record["previous"]
        else:
            db.session.delete(row)
        return []


register(QuoteLibraryImporter())
register(DailyScheduleImporter())
