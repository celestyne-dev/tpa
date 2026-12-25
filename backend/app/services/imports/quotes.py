"""Quote and affirmation imports (``tpa.quotes/1``) into draft quote collections.

Quotes on TPA live in quote collections (``articles.content_type = 'quotes'``, see
docs/quotes.md): an introduction, then numbered lists with one quote per line ending in
``— Attribution``, with images between quotes. This importer turns rows into such
collections, so everything else (editor, review, SEO quality checks, indexing off until
reviewed, publishing) is unchanged. No new tables.

Input:

- **CSV** (header row): ``text`` (or ``quote`` / ``affirmation``), ``author`` /
  ``attribution``, ``source``, ``verified``, ``collection``, ``collection_slug``, ``topic``,
  ``tags``, ``image``, ``alt``, ``theme``, ``reflection``, ``practice``, ``date``;
- **JSON**: ``{"schema": "tpa.quotes/1", "kind": "quotes" | "affirmations",
  "collections": [{"title", "slug", "excerpt", "intro", "topic", "tags", "items": [...]}]}``
  or a plain list of items;
- **Markdown**: one collection with front matter (as an article with ``content_type:
  quotes``); handled by the article importer.

Attributions are never invented. A quote without an author is attributed "Unknown" and
flagged; ``verified: false`` (or an empty source) keeps a visible warning for editors.
Publication dates and statuses are ignored: collections are drafts and stay un-indexed.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from typing import Any

from sqlalchemy import select

from ...extensions import db
from ...models import Article, Tag, Topic
from ...utils.errors import APIError, ValidationError
from ...utils.validation import SLUG_RE, plain_text_problem, slugify
from .articles import ArticleImporter, _lookup
from .engine import Item, Parsed, register
from .package import MAX_IMAGE_BYTES, Package, as_list, decode_text, load_json

SCHEMA = "tpa.quotes/1"
MAX_ROWS = 2000
MAX_PER_COLLECTION = 300
TEXT_KEYS = ("text", "quote", "affirmation")
AUTHOR_KEYS = ("author", "attribution", "cite")
IMAGE_TYPES = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif")
_SPACE = re.compile(r"\s+")
_QUOTE_MARKS = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'"})


def normalise(text: str) -> str:
    """Comparison key for duplicate detection (case, accents, quotes and spaces ignored)."""
    text = unicodedata.normalize("NFKD", text or "").translate(_QUOTE_MARKS)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[\"'.,!?;:()\-–—]", " ", text.lower())
    return _SPACE.sub(" ", text).strip()


def _flag(value: Any) -> bool | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "y", "verified")


def _existing_quotes() -> dict[str, str]:
    """normalised quote text -> title of the collection that already has it."""
    found: dict[str, str] = {}
    for title, body in db.session.execute(
        select(Article.title, Article.body).where(Article.content_type == "quotes")
    ):
        for block in body or []:
            if block.get("type") == "list":
                for item in block.get("items", []):
                    text = re.split(r"\s+—\s+", item)[0]
                    found.setdefault(normalise(text), title)
    return found


class QuotesImporter(ArticleImporter):
    kind = "quotes"
    label = "Quotes and affirmations"
    templates = [
        {"name": "quotes-example.csv", "label": "Quotes (CSV)"},
        {"name": "affirmations-example.csv", "label": "Affirmations (CSV)"},
        {"name": "quotes-example.json", "label": "Quotes (JSON)"},
    ]

    def parse(self, package: Package, actor) -> Parsed:
        if package.format == "markdown":
            parsed = super().parse(package, actor)
            for item in parsed.items:
                if item.data.get("payload", {}).get("content_type") != "quotes":
                    item.errors.append("Add `content_type: quotes` to the front matter.")
            return parsed
        parsed = Parsed()
        try:
            groups, kind = self._groups(package)
        except ValidationError as exc:
            parsed.errors.append(exc.message)
            return parsed
        existing = _existing_quotes()
        seen: dict[str, str] = {}
        images: dict[str, int] = {}
        for index, group in enumerate(groups):
            item = Item(index=index, type="article", source=package.name)
            try:
                self._collection(package, group, kind, item, existing, seen, images)
            except ValidationError as exc:
                item.errors.append(exc.message)
            parsed.items.append(item)
        return parsed

    # ---- reading ------------------------------------------------------------------------

    def _groups(self, package: Package) -> tuple[list[dict[str, Any]], str]:
        name = next(
            (p for p in package.files if p.lower().endswith((".csv", ".json"))),
            None,
        )
        if name is None:
            raise ValidationError("Upload a .csv or .json file (or a ZIP with one and images).")
        text = decode_text(package.files[name], name)
        if name.lower().endswith(".csv"):
            rows = self._csv(text)
            kind = (
                "affirmations"
                if rows and "affirmation" in rows[0] and "quote" not in rows[0]
                else "quotes"
            )
            return self._group_rows(rows, kind), kind
        data = load_json(text, name)
        if isinstance(data, list):
            return self._group_rows(data, "quotes"), "quotes"
        if not isinstance(data, dict):
            raise ValidationError("The JSON must be an object or a list of quotes.")
        if data.get("schema") not in (None, SCHEMA):
            raise ValidationError(f"schema must be {SCHEMA}.")
        kind = "affirmations" if data.get("kind") == "affirmations" else "quotes"
        if "collections" in data:
            groups = []
            for col in as_list(data["collections"]):
                if not isinstance(col, dict):
                    raise ValidationError("Each collection must be an object.")
                groups.append({**col, "items": as_list(col.get("items"))})
            return groups, kind
        return self._group_rows(as_list(data.get("items")), kind), kind

    def _csv(self, text: str) -> list[dict[str, str]]:
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            raise ValidationError("The CSV has no header row.")
        headers = [h.strip().lower() for h in reader.fieldnames]
        if not set(headers) & set(TEXT_KEYS):
            raise ValidationError("The CSV needs a text (or quote / affirmation) column.")
        rows = []
        for n, row in enumerate(reader):
            if n >= MAX_ROWS:
                raise ValidationError(f"At most {MAX_ROWS} rows per import.")
            clean = {
                (k or "").strip().lower(): (v or "").strip()
                for k, v in row.items()
                if k is not None and not isinstance(v, list)
            }
            if any(clean.values()):
                rows.append(clean)
        return rows

    def _group_rows(self, rows: list[Any], kind: str) -> list[dict[str, Any]]:
        groups: dict[str, dict[str, Any]] = {}
        default = "Affirmations" if kind == "affirmations" else "Imported quotes"
        for row in rows:
            if not isinstance(row, dict):
                raise ValidationError("Each quote must be a set of named fields.")
            key = str(row.get("collection_slug") or row.get("collection") or default).strip()
            group = groups.setdefault(
                key,
                {
                    "title": str(row.get("collection") or default).strip(),
                    "slug": str(row.get("collection_slug") or "").strip(),
                    "topic": row.get("topic") or row.get("theme"),
                    "items": [],
                },
            )
            group["items"].append(row)
        return list(groups.values())

    # ---- one collection -----------------------------------------------------------------

    def _collection(self, package, group, kind, item: Item, existing, seen, images) -> None:
        title = str(group.get("title") or "").strip()[:200]
        if not title:
            item.errors.append("Each collection needs a title.")
        slug = str(group.get("slug") or "").strip() or slugify(title)[:200].strip("-")
        item.title, item.slug = title, slug
        if not SLUG_RE.match(slug or "-"):
            item.errors.append("Slug: use lowercase letters, numbers and hyphens.")
        elif problem := self.check_slug(slug):
            item.errors.append(
                f"Slug: {problem} Existing collections are not changed by imports; "
                "choose a new slug or add the quotes in the editor."
            )
        rows = group["items"]
        if not rows:
            item.errors.append("The collection has no quotes.")
        if len(rows) > MAX_PER_COLLECTION:
            item.errors.append(f"A collection can hold at most {MAX_PER_COLLECTION} quotes.")
        blocks: list[dict[str, Any]] = []
        intro = str(group.get("intro") or "").strip()
        if intro:
            blocks.append({"type": "paragraph", "text": intro})
        else:
            item.warnings.append(
                "No introduction: add an original introduction before publishing "
                "(quality checklist)."
            )
        pending: list[str] = []
        number = 1
        unverified = 0
        image_meta: dict[int, dict[str, str]] = {}

        def flush():
            nonlocal number
            if pending:
                block: dict[str, Any] = {"type": "list", "ordered": True, "items": list(pending)}
                if number > 1:
                    block["start"] = number
                blocks.append(block)
                number += len(pending)
                pending.clear()

        for r, row in enumerate(rows[:MAX_PER_COLLECTION]):
            where = f"Row {r + 1}"
            text = next((str(row[k]).strip() for k in TEXT_KEYS if row.get(k)), "")
            if not text:
                item.errors.append(f"{where}: the text is empty.")
                continue
            text = text.strip().strip('"“”').strip()
            if problem := plain_text_problem(text):
                item.errors.append(f"{where}: {problem}")
                continue
            if len(text) > 900:
                item.errors.append(f"{where}: at most 900 characters.")
                continue
            key = normalise(text)
            if key in seen:
                item.warnings.append(
                    f'{where}: repeats a quote earlier in this import ("{text[:60]}").'
                )
            seen.setdefault(key, title)
            if key in existing:
                item.warnings.append(
                    f'{where}: already in the collection "{existing[key]}" ("{text[:60]}").'
                )
            author = next((str(row[k]).strip() for k in AUTHOR_KEYS if row.get(k)), "")
            verified = _flag(row.get("verified"))
            if kind == "quotes":
                if not author:
                    author = "Unknown"
                    unverified += 1
                    item.warnings.append(f'{where}: no author; shown as "Unknown" for review.')
                elif verified is False or (verified is None and not row.get("source")):
                    unverified += 1
                line = f"{text} — {author}"
                if row.get("source"):
                    line += f", {str(row['source']).strip()}"
            else:
                line = text if not author else f"{text} — {author}"
            reflection = str(row.get("reflection") or "").strip()
            practice = str(row.get("practice") or row.get("suggested_practice") or "").strip()
            for ignored in ("date", "publication_date", "status", "published_at"):
                if row.get(ignored):
                    item.warnings.append(
                        f"{where}: {ignored} was ignored; collections are published or "
                        "scheduled in the editor."
                    )
                    break
            if reflection or practice:
                flush()
                blocks.append({"type": "pullquote", "text": line[:400]})
                if reflection:
                    blocks.append({"type": "paragraph", "text": reflection})
                if practice:
                    blocks.append(
                        {
                            "type": "exercise",
                            "id": f"practice-{r + 1}",
                            "title": "Suggested practice",
                            "prompt": practice,
                            "required": False,
                            "allow_response": True,
                        }
                    )
            else:
                pending.append(line)
            if row.get("image"):
                media_id = self._image(package, str(row["image"]), where, item, images)
                if media_id:
                    flush()
                    block = {"type": "image", "media_id": media_id, "align": "center"}
                    alt = str(row.get("alt") or "").strip()
                    if alt:
                        block["alt"] = alt[:300]
                    else:
                        item.warnings.append(f"{where}: the image has no alt text.")
                    blocks.append(block)
                    if media_id >= 2_000_000_000:
                        image_meta.setdefault(
                            media_id, {"path": images_path(images, media_id), "alt": alt}
                        )
        flush()
        if unverified:
            item.warnings.insert(
                0,
                f"{unverified} attribution(s) are unverified: check them before publishing.",
            )
        payload: dict[str, Any] = {
            "content_type": "quotes",
            "title": title,
            "slug": slug,
            "body": blocks,
            "excerpt": str(group.get("excerpt") or "").strip()[:500],
        }
        topic_ref = group.get("topic")
        if topic_ref:
            topic = _lookup(Topic, str(topic_ref))
            if topic is None:
                item.warnings.append(f'Topic "{topic_ref}" was not found; left empty.')
            else:
                payload["primary_topic_id"] = topic.id
        tag_ids = []
        for value in as_list(group.get("tags")):
            tag = _lookup(Tag, str(value))
            if tag is None:
                item.warnings.append(f'Tag "{value}" does not exist; skipped.')
            else:
                tag_ids.append(tag.id)
        if tag_ids:
            payload["tag_ids"] = tag_ids
        try:
            from ..courses.content import validate_editorial_blocks

            validate_editorial_blocks(blocks)
        except APIError as exc:
            from .articles import _flatten

            item.errors += [f"Content: {m}" for m in _flatten(exc.details) or [exc.message]]
        item.summary = {
            "content_type": "quotes",
            "kind": kind,
            "quotes": sum(len(b["items"]) for b in blocks if b["type"] == "list")
            + sum(1 for b in blocks if b["type"] == "pullquote"),
            "blocks": len(blocks),
            "images": len(image_meta),
            "unverified": unverified,
            "outline": [
                {"type": b["type"], "text": str(b.get("text") or "")[:120]} for b in blocks[:60]
            ],
            "status": "draft",
        }
        item.data = {"payload": payload, "images": image_meta, "new_tags": []}

    def _image(self, package, ref, where, item, images) -> int | None:
        if ref.startswith("media:"):
            refs = _Refs(item)
            return refs.existing(ref[6:], where)
        if package.format != "zip":
            item.errors.append(f"{where}: images need a ZIP package (or media:123).")
            return None
        try:
            path = package.resolve(ref)
        except ValidationError as exc:
            item.errors.append(f"{where}: {exc.message}")
            return None
        if path not in package.files or not path.lower().endswith(IMAGE_TYPES):
            item.errors.append(f'{where}: "{ref}" is not an image in the package.')
            return None
        if len(package.files[path]) > MAX_IMAGE_BYTES:
            item.errors.append(f'{where}: "{ref}" is larger than 10 MB.')
            return None
        return images.setdefault(path, 2_000_000_000 + len(images) + 1)


def images_path(images: dict[str, int], temp: int) -> str:
    return next(path for path, value in images.items() if value == temp)


class _Refs:
    def __init__(self, item):
        self.item = item

    def existing(self, raw, where):
        from ...models import MediaAsset

        asset = db.session.get(MediaAsset, int(raw)) if raw.isdigit() else None
        if asset is None or asset.status != "active" or asset.visibility != "public":
            self.item.errors.append(f"{where}: media:{raw} is not an active public image.")
            return None
        return asset.id


register(QuotesImporter())
