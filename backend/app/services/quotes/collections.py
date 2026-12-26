"""Quote collections and the structured library.

A collection (an article with ``content_type = 'quotes'``) can now hold ``quote_list``
blocks that *reference* quote records::

    {"type": "quote_list", "items": [{"quote_id": 12, "highlight": false}, …]}

Everything else in the collection (introduction, headings, reflections, images between
groups, exercises, key points) stays ordinary blocks, so existing collections, URLs, SEO
and the editor are unchanged. Numbering of ``quote_list`` items is continuous across the
collection and computed when the page is rendered. One quote can be used by any number of
collections without duplicate records; ``CollectionQuote`` indexes which collection uses
which quote (rebuilt from the body on every save).

Also here: the read-only analysis of existing collections (``analyse``), used by the
extraction utility to propose quote records without touching the collection.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select

from ...extensions import db
from ...models import Article, CollectionQuote, Quote
from . import text as qtext
from .library import is_live, live_condition

MAX_QUOTE_LIST_ITEMS = 150
_ATTRIBUTION = re.compile(
    r"^(?P<text>.*\S)\s+[—–]\s+(?P<author>[^,—–]{1,120}?)(?:,\s*(?P<source>.{1,200}))?$"
)
_INSTRUCTION_START = re.compile(
    r"^(try|write|take|ask|notice|list|choose|pick|set|spend|make|start|stop|think about|"
    r"reflect on|consider|remember to|step \d|day \d)\b",
    re.IGNORECASE,
)


def placeholder_problem(*values: Any) -> str | None:
    from ..content_templates import placeholder_issue

    return placeholder_issue(*values)


# ---- the quote_list block ------------------------------------------------------------------


def validate_quote_list(block: dict[str, Any], errors: list[str]) -> dict[str, Any]:
    allowed = {"type", "items", "uid"}
    if unknown := set(block) - allowed:
        errors.append(f"Unknown field(s): {', '.join(sorted(unknown))}.")
    items = block.get("items")
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_QUOTE_LIST_ITEMS:
        errors.append(f"A quote list holds between 1 and {MAX_QUOTE_LIST_ITEMS} quotes.")
        return {"type": "quote_list", "items": []}
    out, seen = [], set()
    for n, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"Quote {n + 1}: choose a quote.")
            continue
        qid = item.get("quote_id")
        if not isinstance(qid, int) or isinstance(qid, bool) or qid <= 0:
            errors.append(f"Quote {n + 1}: choose a quote.")
            continue
        if qid in seen:
            errors.append(f"Quote {n + 1}: the same quote is listed twice.")
            continue
        seen.add(qid)
        highlight = item.get("highlight", False)
        if not isinstance(highlight, bool):
            errors.append(f"Quote {n + 1}: highlight must be true or false.")
            highlight = False
        out.append({"quote_id": qid, "highlight": highlight})
    if seen:
        found = set(db.session.scalars(select(Quote.id).where(Quote.id.in_(seen))))
        for missing in sorted(seen - found):
            errors.append(f"Quote {missing} doesn't exist.")
    return {"type": "quote_list", "items": out}


def quote_ids(body: list[dict[str, Any]] | None) -> list[int]:
    ids: list[int] = []
    for block in body or []:
        if isinstance(block, dict) and block.get("type") == "quote_list":
            ids += [i["quote_id"] for i in block.get("items", []) if isinstance(i, dict)]
    return list(dict.fromkeys(ids))


def sync(article: Article) -> None:
    """Rebuild the collection → quote index from the live body (``block`` rows only; quotes
    linked by the extraction utility are kept)."""
    if article.content_type != "quotes" or article.id is None:
        return
    wanted = quote_ids(article.body)
    rows = {
        r.quote_id: r
        for r in db.session.scalars(
            select(CollectionQuote).where(CollectionQuote.collection_id == article.id)
        )
    }
    for position, qid in enumerate(wanted):
        row = rows.pop(qid, None)
        if row is None:
            db.session.add(
                CollectionQuote(
                    collection_id=article.id, quote_id=qid, position=position, source="block"
                )
            )
        else:
            row.position = position
            row.source = "block"
    for row in rows.values():
        if row.source == "block":
            db.session.delete(row)


def unpublished_references(article: Article) -> list[str]:
    ids = quote_ids(article.body)
    if not ids:
        return []
    out = []
    for quote in db.session.scalars(select(Quote).where(Quote.id.in_(ids))):
        if is_live(quote):
            continue
        state = quote.status.replace("_", " ")
        if quote.status == "published":
            state = "not approved for the site"
        out.append(f"“{quote.text[:60]}” is {state}")
    return out


def expand(body: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Public rendering: resolve ``quote_list`` items to published quotes, with continuous
    numbering. Unpublished or archived quotes are left out (never shown publicly)."""
    ids = quote_ids(body)
    if not ids:
        return body
    from .public import card

    quotes = {
        q.id: q
        for q in db.session.scalars(select(Quote).where(Quote.id.in_(ids), live_condition()))
    }
    number = 1
    out = []
    for block in body:
        if block.get("type") != "quote_list":
            out.append(block)
            continue
        items = []
        for item in block.get("items", []):
            quote = quotes.get(item.get("quote_id"))
            if quote is None:
                continue
            items.append({**card(quote), "highlight": bool(item.get("highlight"))})
        if items:
            out.append({"type": "quote_list", "start": number, "items": items})
            number += len(items)
    return out


# ---- analysis of existing collections (read-only) ----------------------------------------


def _split(line: str) -> tuple[str, str | None, str | None]:
    match = _ATTRIBUTION.match(line.strip())
    if not match:
        return qtext.tidy(line), None, None
    return (
        qtext.tidy(match["text"]),
        match["author"].strip(),
        (match["source"] or "").strip() or None,
    )


def _strip_formatting(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"\1", text)
    return re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)


def classify_line(line: str) -> tuple[str, str]:
    """("quote" | "ambiguous" | "instruction", reason)."""
    plain = _strip_formatting(line).strip()
    text, author, _source = _split(plain)
    if author:
        if len(text) > 600:
            return "ambiguous", "very long for a quote"
        return "quote", "ends with an attribution"
    if _INSTRUCTION_START.match(text):
        return "instruction", "reads like an instruction"
    if len(text) < 12:
        return "instruction", "too short to be a quote"
    return "ambiguous", "no attribution"


def analyse(article: Article) -> dict[str, Any]:
    """Candidates in one collection's live body. Nothing is written.

    Only numbered lists and pull quotes are considered; key points, examples, exercises,
    callouts and bullet lists are reported as skipped (never treated as quotes).
    """
    candidates: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for index, block in enumerate(article.body or []):
        kind = block.get("type")
        if kind == "list" and block.get("ordered"):
            for n, item in enumerate(block.get("items", [])):
                verdict, reason = classify_line(str(item))
                text, author, source = _split(_strip_formatting(str(item)))
                candidates.append(
                    {
                        "block": index,
                        "item": n,
                        "original": str(item),
                        "text": text,
                        "author": author,
                        "source": source,
                        "verdict": verdict,
                        "reason": reason,
                    }
                )
        elif kind in ("pullquote", "quote"):
            text = qtext.tidy(_strip_formatting(str(block.get("text") or "")))
            author = (block.get("cite") or "").strip() or None
            parsed_text, parsed_author, source = _split(text)
            candidates.append(
                {
                    "block": index,
                    "item": None,
                    "original": str(block.get("text") or ""),
                    "text": parsed_text if parsed_author and not author else text,
                    "author": author or parsed_author,
                    "source": source,
                    "verdict": "quote" if (author or parsed_author) else "ambiguous",
                    "reason": "pull quote"
                    + ("" if (author or parsed_author) else ", no attribution"),
                }
            )
        elif kind == "list":
            skipped.append(
                {"block": index, "type": "bullet list", "items": len(block.get("items", []))}
            )
        elif kind in ("key_points", "exercise", "example", "callout", "further_reading"):
            skipped.append({"block": index, "type": kind})
    # Duplicates: inside this collection and against the library.
    seen: dict[str, int] = {}
    fps = {qtext.fingerprint(c["text"]) for c in candidates if c["text"]}
    library = {
        fp: (qid, status)
        for qid, fp, status in db.session.execute(
            select(Quote.id, Quote.fingerprint, Quote.status).where(
                Quote.fingerprint.in_(fps or {""})
            )
        )
    }
    for c in candidates:
        fp = qtext.fingerprint(c["text"])
        c["fingerprint"] = fp
        c["duplicate_in_collection"] = fp in seen
        seen.setdefault(fp, len(seen))
        match = library.get(fp)
        c["existing_quote_id"] = match[0] if match else None
        c["existing_status"] = match[1] if match else None
    return {
        "collection": {
            "id": article.id,
            "title": article.title,
            "slug": article.slug,
            "status": article.status,
        },
        "candidates": candidates,
        "skipped": skipped,
        "counts": {
            "quotes": sum(1 for c in candidates if c["verdict"] == "quote"),
            "ambiguous": sum(1 for c in candidates if c["verdict"] == "ambiguous"),
            "instructions": sum(1 for c in candidates if c["verdict"] == "instruction"),
            "already_in_library": sum(1 for c in candidates if c["existing_quote_id"]),
            "duplicates_in_collection": sum(1 for c in candidates if c["duplicate_in_collection"]),
        },
    }


def extraction_package(articles: list[Article], include_ambiguous: bool = False) -> dict[str, Any]:
    """A ``tpa.quote-library/1`` JSON document proposing records for the selected
    collections. It is reviewed and imported through the normal importer (preview,
    duplicate checks, explicit confirmation, undo), so the analysis itself writes nothing.
    Quotes already in the library are referenced, not re-created."""
    items = []
    for article in articles:
        report = analyse(article)
        for c in report["candidates"]:
            if c["verdict"] == "instruction" or (
                c["verdict"] == "ambiguous" and not include_ambiguous
            ):
                continue
            if c["duplicate_in_collection"]:
                continue
            entry: dict[str, Any] = {
                "external_id": f"extract-{article.id}-{c['fingerprint'][:12]}",
                "text": c["text"],
                "content_type": "attributed" if c["author"] else "message",
                "collection_link": article.slug,
                "editorial_notes": (
                    f"Extracted from the collection “{article.title}” "
                    f"(block {c['block'] + 1}). Original line: {c['original'][:300]}"
                ),
            }
            if c["author"]:
                entry["author"] = c["author"]
                entry["author_designation"] = "attributed"
            else:
                entry["author_designation"] = "unknown"
            if c["source"]:
                entry["source"] = c["source"]
            if c["verdict"] == "ambiguous":
                entry["review_note"] = f"Ambiguous: {c['reason']}"
            items.append(entry)
    return {
        "schema": "tpa.quote-library/1",
        "generated_by": "quote collection analysis (review before importing)",
        "items": items,
    }
