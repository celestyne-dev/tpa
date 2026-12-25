"""Markdown <-> TPA article blocks (``app/cms/blocks.py``).

A deliberately small, line-based converter for the Markdown people (and AI tools) write
for articles. It never produces HTML: every construct maps onto an existing block type,
and anything it can't map is reported with its line number instead of being dropped.

| Markdown | Block |
| --- | --- |
| paragraph (``**bold**``, ``*italic*``, ``[label](href)`` kept) | paragraph |
| ``## Heading`` / ``### Heading`` | heading (level 2 / 3) |
| ``- item`` / ``1. item`` | list (ordered keeps its start number) |
| ``> text`` with ``> — Name`` last | quote with citation |
| ``> [!TIP] Title`` (NOTE, INFO, TIP, WARNING, CAUTION, IMPORTANT, SUCCESS) | callout |
| ``![Alt](media/photo.jpg "Caption")`` or ``![Alt](media:123)`` | image |
| a line holding only a YouTube/Vimeo URL (or ``[Title](url)``) | video |
| GitHub table | table |
| ``---`` | divider |
| ``::: pullquote`` / ``cta`` / ``resource`` / ``button`` / ``callout`` | that block |
| ``## Sources`` (or References) followed by a list of links | sources |

Raw HTML, code blocks and footnotes are refused with a clear message.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ...cms.blocks import parse_video_url
from ...utils.validation import _has_html_tag

CALLOUT_KINDS = {
    "NOTE": "info",
    "INFO": "info",
    "TIP": "tip",
    "WARNING": "warning",
    "CAUTION": "warning",
    "IMPORTANT": "warning",
    "SUCCESS": "success",
}
SOURCES_HEADINGS = {"sources", "references", "sources and references", "further reading"}

_HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$")
_HR = re.compile(r"^[ \t]{0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
_BULLET = re.compile(r"^([ \t]*)[-*+][ \t]+(.*)$")
_ORDERED = re.compile(r"^([ \t]*)(\d{1,5})[.)][ \t]+(.*)$")
_IMAGE = re.compile(r'^!\[([^\]\n]{0,300})\]\(\s*([^\s)"]+)(?:\s+"([^"\n]{0,500})")?\s*\)$')
_LINK_ONLY = re.compile(r"^\[([^\]\n]{1,200})\]\((https://[^\s)]+)\)$")
_CALLOUT = re.compile(r"^\[!([A-Za-z]+)\][ \t]*(.*)$")
_CITE = re.compile(r"^(?:—|–|--|-)[ \t]*(.+)$")
_FENCE = re.compile(r"^(```|~~~)")
_CONTAINER = re.compile(r"^:::[ \t]*([a-z_]+)[ \t]*$")
_KEY_VALUE = re.compile(r"^([a-z_]+)[ \t]*:[ \t]*(.*)$")
_TABLE_SEP = re.compile(r"^\|?[ \t]*:?-{2,}:?[ \t]*(\|[ \t]*:?-{2,}:?[ \t]*)*\|?[ \t]*$")
_SOURCE_ITEM = re.compile(
    r"^\[([^\]\n]{1,300})\]\((https://[^\s)]{1,500})\)(?:[ \t]*(?:—|–|-|,)[ \t]*(.+))?$"
)
_UNDERSCORE_BOLD = re.compile(r"(?<!\w)__(?=\S)(.+?)(?<=\S)__(?!\w)")
_INLINE_CODE = re.compile(r"`([^`\n]+)`")
_FOOTNOTE = re.compile(r"\[\^[^\]]+\]")

# Image references are resolved by the importer: returns a media id, or None after
# recording its own error.
ImageResolver = Callable[[str, str, str, int], "int | None"]


@dataclass
class Conversion:
    blocks: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    h1: str | None = None


def _inline(text: str) -> str:
    text = _UNDERSCORE_BOLD.sub(lambda m: f"**{m.group(1)}**", text)
    text = _INLINE_CODE.sub(lambda m: m.group(1), text)
    return text.replace("  \n", " ").strip()


def _join(lines: list[str]) -> str:
    return _inline(" ".join(line.strip() for line in lines if line.strip()))


def _split_row(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]
    cells, current, escaped = [], [], False
    for ch in line:
        if escaped:
            current.append(ch)
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == "|":
            cells.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
    cells.append("".join(current).strip())
    return [_inline(c) for c in cells]


def to_blocks(
    markdown: str, resolve_image: ImageResolver | None = None, *, lesson: bool = False
) -> Conversion:
    """Convert Markdown. ``lesson=True`` also accepts the lesson blocks (``::: key_points``,
    ``example``, ``exercise``, ``checklist``, ``further_reading``, ``download``) and turns a
    Sources list into further reading (lessons have no sources block)."""
    out = Conversion()
    lines = markdown.split("\n")
    n = len(lines)
    i = 0
    pending_sources = False

    def err(line_no: int, message: str) -> None:
        out.errors.append(f"Line {line_no}: {message}")

    while i < n:
        raw = lines[i]
        line = raw.rstrip()
        stripped = line.strip()
        line_no = i + 1
        if not stripped:
            i += 1
            continue

        if _FENCE.match(stripped):
            err(line_no, "code blocks are not supported in articles.")
            i += 1
            while i < n and not _FENCE.match(lines[i].strip()):
                i += 1
            i += 1
            continue

        if _has_html_tag(stripped) or stripped.startswith("<!--"):
            err(line_no, "raw HTML is not allowed. Use Markdown instead.")
            i += 1
            continue

        if _FOOTNOTE.search(stripped):
            err(line_no, "footnotes are not supported; use a Sources list instead.")

        # ::: containers
        container = _CONTAINER.match(stripped)
        if container:
            kind = container.group(1)
            body: list[str] = []
            i += 1
            while i < n and lines[i].strip() != ":::":
                body.append(lines[i].rstrip())
                i += 1
            if i >= n:
                err(line_no, f'the "::: {kind}" block is not closed with ":::".')
            i += 1
            block = _container(kind, body, line_no, out, lesson=lesson)
            if block:
                out.blocks.append(block)
            continue

        heading = _HEADING.match(stripped)
        if heading:
            level, text = len(heading.group(1)), _inline(heading.group(2))
            i += 1
            if text.strip("*_ ").lower() in SOURCES_HEADINGS:
                pending_sources = True
                continue
            pending_sources = False
            if level == 1:
                if out.h1 is None and not out.blocks:
                    out.h1 = text
                    continue
                out.warnings.append(f"Line {line_no}: a level-1 heading became a level-2 heading.")
                level = 2
            elif level > 3:
                out.warnings.append(
                    f"Line {line_no}: heading level {level} became level 3 (articles use 2 and 3)."
                )
                level = 3
            out.blocks.append({"type": "heading", "level": level, "text": text})
            continue

        if _HR.match(stripped):
            out.blocks.append({"type": "divider"})
            i += 1
            continue

        image = _IMAGE.match(stripped)
        if image:
            alt, ref, caption = image.group(1).strip(), image.group(2), (image.group(3) or "")
            media_id = resolve_image(ref, alt, caption, line_no) if resolve_image else None
            if resolve_image is None:
                err(line_no, "images need a package or a media library reference.")
            if media_id is not None:
                block: dict[str, Any] = {"type": "image", "media_id": media_id, "align": "center"}
                if alt:
                    block["alt"] = alt
                if caption:
                    block["caption"] = caption.strip()
                out.blocks.append(block)
            i += 1
            continue

        # A line that is only a video link (bare, or written as [Title](url)).
        link_only = _LINK_ONLY.match(stripped)
        candidate = link_only.group(2) if link_only else (None if " " in stripped else stripped)
        video = parse_video_url(candidate) if candidate else None
        if video is not None:
            title = link_only.group(1) if link_only else "Video"
            out.blocks.append(
                {"type": "video", "provider": video[0], "video_id": video[1], "title": title}
            )
            i += 1
            continue

        # Tables: a header row followed by a separator row.
        if stripped.startswith("|") and i + 1 < n and _TABLE_SEP.match(lines[i + 1].strip()):
            rows = [_split_row(stripped)]
            i += 2
            while i < n and lines[i].strip().startswith("|"):
                rows.append(_split_row(lines[i]))
                i += 1
            width = len(rows[0])
            fixed = []
            for r, row in enumerate(rows):
                if len(row) != width:
                    out.warnings.append(
                        f"Line {line_no}: table row {r + 1} had {len(row)} cells; "
                        f"it was adjusted to {width}."
                    )
                fixed.append((row + [""] * width)[:width])
            out.blocks.append({"type": "table", "rows": fixed, "header_row": True})
            continue

        if stripped.startswith(">"):
            quote_lines = []
            while i < n and lines[i].strip().startswith(">"):
                quote_lines.append(lines[i].strip()[1:].strip())
                i += 1
            out.blocks.append(_quote(quote_lines, line_no, out))
            continue

        bullet, ordered = _BULLET.match(line), _ORDERED.match(line)
        if bullet or ordered:
            is_ordered = bool(ordered)
            start = int(ordered.group(2)) if ordered else 1
            items: list[str] = []
            nested_warned = False
            while i < n:
                current = lines[i].rstrip()
                b, o = _BULLET.match(current), _ORDERED.match(current)
                match = o if is_ordered else b
                other = b if is_ordered else o
                if match and not match.group(1):
                    items.append(match.group(match.lastindex))
                elif (match or other) and (match or other).group(1):
                    if not nested_warned:
                        out.warnings.append(
                            f"Line {i + 1}: nested list items were flattened into the list."
                        )
                        nested_warned = True
                    items.append((match or other).group((match or other).lastindex))
                elif current.strip() and current.startswith((" ", "\t")) and items:
                    items[-1] += " " + current.strip()
                else:
                    break
                i += 1
            items = [_inline(item) for item in items]
            if pending_sources:
                sources = _sources(items, line_no, out)
                if sources and lesson:
                    sources = {
                        "type": "further_reading",
                        "title": "Sources",
                        "items": [
                            {"label": e["title"], "href": e["url"]}
                            | ({"note": e["publisher"]} if e.get("publisher") else {})
                            for e in sources["items"]
                        ][:12],
                    }
                if sources:
                    out.blocks.append(sources)
                pending_sources = False
                continue
            block = {"type": "list", "items": items, "ordered": is_ordered}
            if is_ordered and start > 1:
                block["start"] = start
            out.blocks.append(block)
            continue

        # Paragraph: consecutive lines until a blank line or another block starts.
        para = [stripped]
        i += 1
        while i < n:
            nxt = lines[i].strip()
            if (
                not nxt
                or _HEADING.match(nxt)
                or _HR.match(nxt)
                or nxt.startswith((">", "|", ":::", "```", "~~~"))
                or _BULLET.match(lines[i])
                or _ORDERED.match(lines[i])
                or _IMAGE.match(nxt)
            ):
                break
            para.append(nxt)
            i += 1
        text = _join(para)
        if pending_sources:
            out.warnings.append(
                f"Line {line_no}: text under the Sources heading was kept as a paragraph; "
                "sources must be a list of [title](https://…) links."
            )
            out.blocks.append({"type": "heading", "level": 2, "text": "Sources"})
            pending_sources = False
        out.blocks.append({"type": "paragraph", "text": text})

    if pending_sources:
        out.warnings.append("The Sources heading had no list of links under it; it was dropped.")
    return out


def _quote(quote_lines: list[str], line_no: int, out: Conversion) -> dict[str, Any]:
    first = quote_lines[0] if quote_lines else ""
    callout = _CALLOUT.match(first)
    if callout:
        kind = callout.group(1).upper()
        tone = CALLOUT_KINDS.get(kind)
        if tone is None:
            out.warnings.append(f'Line {line_no}: unknown callout "[!{kind}]" shown as a note.')
            tone = "info"
        block: dict[str, Any] = {"type": "callout", "tone": tone, "text": _join(quote_lines[1:])}
        title = _inline(callout.group(2))
        if title:
            block["title"] = title
        if not block["text"]:
            if title:
                block["text"] = block.pop("title")
            else:
                out.errors.append(f"Line {line_no}: the callout is empty.")
        return block
    cite = None
    body = list(quote_lines)
    while body and not body[-1]:
        body.pop()
    if len(body) > 1 and (m := _CITE.match(body[-1])):
        cite = _inline(m.group(1))
        body = body[:-1]
    block = {"type": "quote", "text": _join(body)}
    if cite:
        block["cite"] = cite
    return block


def _sources(items: list[str], line_no: int, out: Conversion) -> dict[str, Any] | None:
    entries = []
    for k, item in enumerate(items):
        match = _SOURCE_ITEM.match(item.strip())
        if not match:
            out.errors.append(
                f"Line {line_no}: source {k + 1} must be written as [Title](https://…) "
                "optionally followed by — Publisher."
            )
            continue
        entry = {"title": match.group(1).strip(), "url": match.group(2)}
        if match.group(3):
            entry["publisher"] = match.group(3).strip()[:120]
        entries.append(entry)
    if not entries:
        return None
    return {"type": "sources", "title": "Sources", "items": entries}


def _fields(body: list[str]) -> tuple[dict[str, str], list[str]]:
    values: dict[str, str] = {}
    rest: list[str] = []
    for line in body:
        match = _KEY_VALUE.match(line.strip())
        if match and not rest:
            values[match.group(1)] = match.group(2).strip()
        else:
            rest.append(line)
    return values, rest


_CHECK_ITEM = re.compile(r"^[-*+][ \t]+(?:\[[ xX]?\][ \t]+)?(.+)$")
_READING_ITEM = re.compile(
    r"^[-*+][ \t]+\[([^\]\n]{1,200})\]\(([^\s)]{1,500})\)(?:[ \t]*(?:—|–|-)[ \t]*(.+))?$"
)


def _flag(value: str | None, default: bool) -> bool | str:
    if value is None or value == "":
        return default
    lowered = value.strip().lower()
    if lowered in ("true", "yes", "y", "1"):
        return True
    if lowered in ("false", "no", "n", "0"):
        return False
    return value  # left as text: the block validator reports it


def _list_items(lines: list[str]) -> list[str]:
    items: list[str] = []
    for line in lines:
        stripped = line.strip()
        match = _CHECK_ITEM.match(stripped)
        if match:
            items.append(_inline(match.group(1)))
        elif stripped and items:
            items[-1] += " " + _inline(stripped)
    return items


def _lesson_container(kind: str, values: dict, rest: list[str], line_no: int, out: Conversion):
    text = _join([line for line in rest if not _CHECK_ITEM.match(line.strip())])
    if kind == "key_points":
        block: dict[str, Any] = {"type": "key_points", "items": _list_items(rest)}
        if values.get("title"):
            block["title"] = values["title"]
        return block
    if kind == "example":
        return {
            "type": "example",
            "title": values.get("title", "Example"),
            "text": values.get("text") or text,
            "variant": values.get("variant", "example"),
        }
    if kind == "exercise":
        prompt = values.get("prompt") or text
        block = {
            "type": "exercise",
            "id": values.get("id") or _exercise_id(values.get("title") or prompt, out),
            "prompt": prompt,
            "required": _flag(values.get("required"), False),
            "allow_response": _flag(values.get("allow_response"), True),
        }
        if values.get("title"):
            block["title"] = values["title"]
        return block
    if kind == "checklist":
        block = {
            "type": "checklist",
            "items": _list_items(rest),
            "required": _flag(values.get("required"), False),
        }
        if values.get("title"):
            block["title"] = values["title"]
        return block
    if kind == "further_reading":
        items = []
        for line in rest:
            match = _READING_ITEM.match(line.strip())
            if match:
                entry = {"label": match.group(1).strip(), "href": match.group(2)}
                if match.group(3):
                    entry["note"] = match.group(3).strip()
                items.append(entry)
            elif line.strip():
                out.errors.append(
                    f"Line {line_no}: further reading items are written - [Label](https://…)."
                )
        block = {"type": "further_reading", "items": items}
        if values.get("title"):
            block["title"] = values["title"]
        return block
    if kind == "download":
        block = {"type": "download", "file_id": values.get("file_id", "")}
        for key in ("title", "description"):
            if values.get(key):
                block[key] = values[key]
        return block
    if kind == "audio":
        block = {"type": "audio", "file_id": values.get("file_id", "")}
        if values.get("title"):
            block["title"] = values["title"]
        transcript = "\n".join(rest).strip()
        if transcript:
            block["transcript"] = transcript
        return block
    return None


def _exercise_id(source: str, out: Conversion) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", (source or "exercise").lower()).strip("-")[:32] or "exercise"
    used = {b.get("id") for b in out.blocks if b.get("type") == "exercise"}
    candidate, n = base, 2
    while candidate in used:
        candidate, n = f"{base}-{n}", n + 1
    return candidate


LESSON_CONTAINERS = (
    "key_points",
    "example",
    "exercise",
    "checklist",
    "further_reading",
    "download",
    "audio",
)


def _container(
    kind: str, body: list[str], line_no: int, out: Conversion, *, lesson: bool = False
) -> dict | None:
    values, rest = _fields(body)
    if kind in LESSON_CONTAINERS:
        if not lesson:
            out.errors.append(f'Line {line_no}: "::: {kind}" is only available in lessons.')
            return None
        return _lesson_container(kind, values, rest, line_no, out)
    text = _join(rest)
    if kind == "pullquote":
        lines = [line for line in body if line.strip()]
        cite = None
        if len(lines) > 1 and (m := _CITE.match(lines[-1].strip())):
            cite, lines = _inline(m.group(1)), lines[:-1]
        block: dict[str, Any] = {"type": "pullquote", "text": _join(lines)}
        if cite:
            block["cite"] = cite
        return block
    if kind == "callout":
        block = {"type": "callout", "tone": values.get("tone", "info"), "text": text}
        if values.get("title"):
            block["title"] = values["title"]
        return block
    if kind == "cta":
        block = {
            "type": "cta",
            "title": values.get("title", ""),
            "button_label": values.get("button_label", ""),
            "button_href": values.get("button_href", ""),
        }
        if values.get("text") or text:
            block["text"] = values.get("text") or text
        return block
    if kind == "resource":
        block = {"type": "resource", "title": values.get("title", ""), "href": values.get("href")}
        for key in ("description", "label", "kind"):
            if values.get(key):
                block[key] = values[key]
        if text and "description" not in block:
            block["description"] = text
        return block
    if kind == "button":
        block = {"type": "button", "label": values.get("label", ""), "href": values.get("href")}
        for key in ("style", "align"):
            if values.get(key):
                block[key] = values[key]
        return block
    out.errors.append(f'Line {line_no}: "::: {kind}" is not a supported block.')
    return None


# ---- blocks -> Markdown (exports) -------------------------------------------------------


def _media_ref(media_id: Any) -> str:
    return f"media:{media_id}"


def from_blocks(blocks: list[dict[str, Any]], *, media_path: Callable[[int], str] | None = None):
    """Markdown for a block list. Re-importing it gives the same blocks (round trip)."""
    ref = media_path or _media_ref
    parts: list[str] = []
    for block in blocks or []:
        kind = block.get("type")
        if kind == "paragraph":
            parts.append(block["text"])
        elif kind == "heading":
            parts.append(("##" if block.get("level", 2) == 2 else "###") + " " + block["text"])
        elif kind == "list":
            start = block.get("start", 1)
            if block.get("ordered"):
                parts.append(
                    "\n".join(f"{start + k}. {item}" for k, item in enumerate(block["items"]))
                )
            else:
                parts.append("\n".join(f"- {item}" for item in block["items"]))
        elif kind == "quote":
            text = f"> {block['text']}"
            if block.get("cite"):
                text += f"\n> — {block['cite']}"
            parts.append(text)
        elif kind == "callout":
            tone = {"info": "NOTE", "tip": "TIP", "warning": "WARNING", "success": "SUCCESS"}[
                block.get("tone", "info")
            ]
            title = f" {block['title']}" if block.get("title") else ""
            parts.append(f"> [!{tone}]{title}\n> {block['text']}")
        elif kind == "divider":
            parts.append("---")
        elif kind == "image":
            caption = f' "{block["caption"]}"' if block.get("caption") else ""
            parts.append(f"![{block.get('alt', '')}]({ref(block['media_id'])}{caption})")
        elif kind == "video":
            url = (
                f"https://www.youtube.com/watch?v={block['video_id']}"
                if block["provider"] == "youtube"
                else f"https://vimeo.com/{block['video_id']}"
            )
            parts.append(f"[{block.get('title', 'Video')}]({url})")
        elif kind == "table":
            rows = block.get("rows") or [[]]

            def row(cells):
                return "| " + " | ".join(str(c).replace("|", "\\|") for c in cells) + " |"

            lines = [row(rows[0]), "| " + " | ".join("---" for _ in rows[0]) + " |"]
            lines += [row(r) for r in rows[1:]]
            parts.append("\n".join(lines))
        elif kind == "pullquote":
            cite = f"\n— {block['cite']}" if block.get("cite") else ""
            parts.append(f"::: pullquote\n{block['text']}{cite}\n:::")
        elif kind == "cta":
            lines = [f"title: {block['title']}"]
            if block.get("text"):
                lines.append(f"text: {block['text']}")
            lines += [
                f"button_label: {block['button_label']}",
                f"button_href: {block['button_href']}",
            ]
            parts.append("::: cta\n" + "\n".join(lines) + "\n:::")
        elif kind == "resource":
            lines = [f"title: {block['title']}", f"href: {block['href']}"]
            for key in ("description", "label", "kind"):
                if block.get(key) and not (key == "kind" and block[key] == "resource"):
                    lines.append(f"{key}: {block[key]}")
            parts.append("::: resource\n" + "\n".join(lines) + "\n:::")
        elif kind == "button":
            lines = [f"label: {block['label']}", f"href: {block['href']}"]
            for key, default in (("style", "primary"), ("align", "left")):
                if block.get(key) and block[key] != default:
                    lines.append(f"{key}: {block[key]}")
            parts.append("::: button\n" + "\n".join(lines) + "\n:::")
        elif kind == "sources":
            items = []
            for item in block.get("items", []):
                line = f"- [{item['title']}]({item['url']})"
                if item.get("publisher"):
                    line += f" — {item['publisher']}"
                items.append(line)
            parts.append("## Sources\n\n" + "\n".join(items))
        elif kind == "key_points":
            head = f"title: {block['title']}\n" if block.get("title") else ""
            items = "\n".join(f"- {i}" for i in block.get("items", []))
            parts.append(f"::: key_points\n{head}{items}\n:::")
        elif kind == "example":
            lines = [f"title: {block['title']}"]
            if block.get("variant", "example") != "example":
                lines.append(f"variant: {block['variant']}")
            parts.append("::: example\n" + "\n".join(lines) + f"\n{block['text']}\n:::")
        elif kind == "exercise":
            lines = [f"id: {block['id']}"]
            if block.get("title"):
                lines.append(f"title: {block['title']}")
            lines.append(f"prompt: {block['prompt']}")
            lines.append(f"required: {'true' if block.get('required') else 'false'}")
            if block.get("allow_response", True) is False:
                lines.append("allow_response: false")
            parts.append("::: exercise\n" + "\n".join(lines) + "\n:::")
        elif kind == "checklist":
            lines = []
            if block.get("title"):
                lines.append(f"title: {block['title']}")
            if block.get("required"):
                lines.append("required: true")
            items = [i["text"] if isinstance(i, dict) else i for i in block.get("items", [])]
            lines += [f"- [ ] {i}" for i in items]
            parts.append("::: checklist\n" + "\n".join(lines) + "\n:::")
        elif kind == "further_reading":
            lines = [f"title: {block['title']}"] if block.get("title") else []
            for i in block.get("items", []):
                note = f" — {i['note']}" if i.get("note") else ""
                lines.append(f"- [{i['label']}]({i['href']}){note}")
            parts.append("::: further_reading\n" + "\n".join(lines) + "\n:::")
        elif kind == "download":
            lines = [f"file_id: {block['file_id']}"]
            for key in ("title", "description"):
                if block.get(key):
                    lines.append(f"{key}: {block[key]}")
            parts.append("::: download\n" + "\n".join(lines) + "\n:::")
        elif kind == "audio":
            lines = [f"file_id: {block['file_id']}"]
            if block.get("title"):
                lines.append(f"title: {block['title']}")
            if block.get("transcript"):
                lines += ["", block["transcript"]]
            parts.append("::: audio\n" + "\n".join(lines) + "\n:::")
        elif kind in ("related", "gallery"):
            # No Markdown form: kept in the JSON export (and listed in front matter).
            continue
        else:
            continue
    return "\n\n".join(parts) + ("\n" if parts else "")
