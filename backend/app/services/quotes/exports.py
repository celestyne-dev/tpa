"""Quotes Studio exports.

Two clearly different things:

- **Quote CSV** (simplified): one row per quote record, for spreadsheets. It does *not*
  describe a collection's editorial structure.
- **Complete collection packages** (JSON / Markdown / ZIP): the whole collection in order —
  introduction, headings, reflections, images between groups, exercises — with every
  structured quote's text, attribution, source, rights and categories. The JSON
  (``tpa.quote-library/1`` with ``collections``) re-imports through Bulk Import.

CSV cells that a spreadsheet would treat as a formula (starting with ``=``, ``+``, ``-``,
``@``, tab or carriage return) are prefixed with an apostrophe. Exports never contain
account, customer, order or credential data, and only public Media Library images.
"""

from __future__ import annotations

import io
import json
import zipfile
from typing import Any

from sqlalchemy import select

from ...extensions import db
from ...models import Article, DailyQuote, MediaAsset, Quote
from ...storage import get_storage
from . import library

CSV_FIELDS = (
    "external_id",
    "text",
    "content_type",
    "author",
    "author_designation",
    "attribution",
    "source",
    "source_url",
    "source_date",
    "language",
    "verification_status",
    "rights_status",
    "categories",
    "emotional_themes",
    "affirmation_categories",
    "tags",
    "reflection",
    "journal_prompt",
    "featured",
    "daily_eligible",
    "allow_social",
    "allow_downloads",
    "status",
    "slug",
)
_FORMULA = ("=", "+", "-", "@", "\t", "\r")


def csv_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    if text.startswith(_FORMULA):
        text = "'" + text
    if any(c in text for c in ',"\n'):
        text = '"' + text.replace('"', '""') + '"'
    return text


def _terms(quote: Quote, kind: str) -> list[str]:
    return [t.slug for t in quote.terms if t.kind == kind]


def quote_record(quote: Quote) -> dict[str, Any]:
    return {
        "external_id": quote.external_id or f"tpa-{quote.public_id}",
        "text": quote.text,
        "title": quote.title or None,
        "content_type": quote.content_type,
        "language": quote.language,
        "author": quote.author_name if quote.author_designation != "tpa" else None,
        "author_designation": quote.author_designation,
        "attribution": quote.attribution or None,
        "source": quote.source_title or None,
        "source_url": quote.source_url,
        "source_date": quote.source_date or None,
        "verification_status": quote.verification_status,
        "verification_notes": quote.verification_notes or None,
        "rights_status": quote.rights_status,
        "categories": _terms(quote, "category"),
        "emotional_themes": _terms(quote, "emotion"),
        "affirmation_categories": _terms(quote, "affirmation"),
        "tags": [t.name for t in quote.tags],
        "reflection": quote.reflection or None,
        "journal_prompt": quote.journal_prompt or None,
        "featured": quote.is_featured,
        "daily_eligible": quote.daily_eligible,
        "allow_social": quote.allow_social,
        "allow_downloads": quote.allow_downloads,
        "image_alt": quote.image_alt or None,
        "status": quote.status,
        "slug": quote.slug,
    }


def _select(args: dict[str, Any]):
    ids = args.get("ids")
    stmt = select(Quote)
    if isinstance(ids, list) and ids:
        stmt = stmt.where(Quote.id.in_([i for i in ids if isinstance(i, int)]))
    if args.get("kind") == "affirmations":
        stmt = stmt.where(Quote.content_type.in_(library.AFFIRMATION_TYPES))
    elif args.get("kind") == "quotes":
        stmt = stmt.where(~Quote.content_type.in_(library.AFFIRMATION_TYPES))
    if args.get("status") in ("draft", "in_review", "scheduled", "published", "archived"):
        stmt = stmt.where(Quote.status == args["status"])
    return stmt.order_by(Quote.id).limit(50000)


def quotes_csv(args: dict[str, Any]) -> str:
    lines = [",".join(CSV_FIELDS)]
    for q in db.session.scalars(_select(args)):
        rec = quote_record(q)
        row = []
        for field in CSV_FIELDS:
            value = rec.get(field)
            if isinstance(value, list):
                value = "|".join(value)
            if isinstance(value, bool):
                value = "true" if value else "false"
            row.append(csv_cell(value))
        lines.append(",".join(row))
    return "\n".join(lines) + "\n"


def quotes_json(args: dict[str, Any]) -> dict[str, Any]:
    kind = "affirmations" if args.get("kind") == "affirmations" else "quotes"
    return {
        "schema": "tpa.quote-library/1",
        "kind": kind,
        "items": [quote_record(q) for q in db.session.scalars(_select(args))],
    }


# ---- collections ----------------------------------------------------------------------------


def _collection_doc(article: Article) -> tuple[dict[str, Any], dict[int, str]]:
    from ..admin import revisions

    values = revisions.working_values(article)
    media: dict[int, str] = {}
    quotes: dict[int, Quote] = {}
    ids = [
        i["quote_id"]
        for b in values.get("body") or []
        if b.get("type") == "quote_list"
        for i in b.get("items", [])
    ]
    if ids:
        quotes = {q.id: q for q in db.session.scalars(select(Quote).where(Quote.id.in_(ids)))}
    body = []
    for block in values.get("body") or []:
        kind = block.get("type")
        if kind == "quote_list":
            body.append(
                {
                    "type": "quote_list",
                    "items": [
                        {
                            **quote_record(quotes[i["quote_id"]]),
                            "highlight": i.get("highlight", False),
                        }
                        for i in block.get("items", [])
                        if i["quote_id"] in quotes
                    ],
                }
            )
            continue
        if kind == "image" and block.get("media_id"):
            asset = db.session.get(MediaAsset, block["media_id"])
            if asset is None or asset.visibility != "public":
                continue
            media[asset.id] = (
                f"images/{asset.id}-{asset.filename}.{asset.storage_key.rsplit('.', 1)[-1]}"
            )
            body.append({**block, "image_file": media[asset.id]})
            continue
        body.append(block)
    doc = {
        "title": values.get("title") or article.title,
        "slug": values.get("slug") or article.slug,
        "excerpt": values.get("excerpt") or "",
        "subtitle": values.get("subtitle") or "",
        "seo_title": values.get("seo_title"),
        "meta_description": values.get("meta_description"),
        "body": body,
        "links": library.links_of("collection", article.id),
    }
    return doc, media


def collection_json(article: Article) -> dict[str, Any]:
    doc, _media = _collection_doc(article)
    return {"schema": "tpa.quote-library/1", "kind": "collection", "collections": [doc]}


def collection_markdown(article: Article) -> str:
    doc, _media = _collection_doc(article)
    out = [
        "---",
        "schema: tpa.quote-library/1",
        "content_type: quotes",
        f"title: {json.dumps(doc['title'])}",
        f"slug: {doc['slug']}",
    ]
    if doc["excerpt"]:
        out.append(f"excerpt: {json.dumps(doc['excerpt'])}")
    out += ["---", ""]
    number = 1
    for block in doc["body"]:
        kind = block.get("type")
        if kind == "heading":
            out += [f"{'#' * (block.get('level') or 2)} {block['text']}", ""]
        elif kind == "paragraph":
            out += [block["text"], ""]
        elif kind == "quote_list":
            for item in block["items"]:
                attribution = item["author"] or (
                    "Think Positive Always" if item["author_designation"] == "tpa" else "Unknown"
                )
                line = f"{number}. {item['text']} — {attribution}"
                if item.get("source"):
                    line += f", {item['source']}"
                out.append(line)
                number += 1
            out.append("")
        elif kind == "list":
            for n, item in enumerate(block.get("items", [])):
                out.append(
                    f"{(block.get('start') or 1) + n}. {item}"
                    if block.get("ordered")
                    else f"- {item}"
                )
            out.append("")
        elif kind in ("quote", "pullquote"):
            out += [f"> {block['text']}" + (f" — {block['cite']}" if block.get("cite") else ""), ""]
        elif kind == "image":
            out += [f"![{block.get('alt') or ''}]({block['image_file']})", ""]
        elif kind == "exercise":
            out += [f"**{block.get('title') or 'Reflection'}:** {block.get('prompt') or ''}", ""]
        elif kind == "key_points":
            out += [
                f"**{block.get('title') or 'Key points'}**",
                *[f"- {p}" for p in block.get("items", [])],
                "",
            ]
        elif kind == "callout":
            out += [f"> **{block.get('title') or 'Note'}:** {block['text']}", ""]
    return "\n".join(out).rstrip() + "\n"


def collection_zip(article: Article) -> bytes:
    doc, media = _collection_doc(article)
    buf = io.BytesIO()
    storage = get_storage()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "collection.json",
            json.dumps(
                {"schema": "tpa.quote-library/1", "kind": "collection", "collections": [doc]},
                indent=2,
                ensure_ascii=False,
            ),
        )
        zf.writestr("collection.md", collection_markdown(article))
        for asset_id, path in media.items():
            asset = db.session.get(MediaAsset, asset_id)
            try:
                zf.writestr(path, storage.read(asset.storage_key, public=True))
            except (OSError, ValueError, RuntimeError):  # missing or unmanaged file
                continue
        zf.writestr(
            "README.txt",
            "Complete quote collection package (tpa.quote-library/1).\nImport "
            "collection.json in Quotes Studio › Bulk import.\n",
        )
    return buf.getvalue()


def daily_csv(kind: str | None) -> str:
    from .daily import export_rows

    lines = ["date,kind,quote,text,note"]
    for r in export_rows(kind, None, None):
        lines.append(",".join(csv_cell(r[k]) for k in ("date", "kind", "quote", "text", "note")))
    return "\n".join(lines) + "\n"


def daily_json(kind: str | None) -> dict[str, Any]:
    from .daily import export_rows

    return {
        "schema": "tpa.daily-schedule/1",
        "entries": [
            {k: r[k] for k in ("date", "kind", "quote", "note")}
            for r in export_rows(kind, None, None)
        ],
    }


def daily_counts() -> int:
    return db.session.query(DailyQuote).count()
