"""Branded HTML version of the transactional emails (Commerce Studio 2027).

The plain-text body stays the source of truth (it is what every template renders and what
tests read); this module turns it into a simple, mobile-friendly HTML alternative in TPA's
colours. Everything is escaped first, then only these patterns are formatted:

- blank lines separate paragraphs; lines starting with "- " become a list;
- a line that is only a URL becomes a button (the first one) or a link;
- other URLs in text become links (https only).

Transactional emails never carry marketing content or newsletter sign-up.
"""

from __future__ import annotations

import html
import re

URL = re.compile(r"https://[^\s<>\"']+")
CREAM, FOREST, SAGE, INK = "#faf6ef", "#3f5a3c", "#e4ebdf", "#2b2a26"


def _inline(text: str) -> str:
    escaped = html.escape(text)
    return URL.sub(
        lambda m: (
            f'<a href="{m.group(0)}" style="color:{FOREST};word-break:break-all">{m.group(0)}</a>'
        ),
        escaped,
    )


def to_html(subject: str, text: str, brand: str) -> str:
    blocks = [b for b in re.split(r"\n\s*\n", text.strip()) if b.strip()]
    parts: list[str] = []
    button_used = False
    for block in blocks:
        lines = [line.rstrip() for line in block.splitlines() if line.strip()]
        if all(line.lstrip().startswith("- ") for line in lines):
            items = "".join(
                f'<li style="margin:0 0 6px">{_inline(line.lstrip()[2:])}</li>' for line in lines
            )
            parts.append(f'<ul style="margin:0 0 16px;padding-left:20px">{items}</ul>')
        elif len(lines) == 1 and URL.fullmatch(lines[0].strip()) and not button_used:
            url = html.escape(lines[0].strip())
            button_used = True
            parts.append(
                f'<p style="margin:8px 0 20px"><a href="{url}" style="display:inline-block;'
                f"background:{FOREST};color:#ffffff;text-decoration:none;padding:12px 22px;"
                f'border-radius:999px;font-weight:600">Open link</a></p>'
                f'<p style="margin:0 0 16px;font-size:13px;color:#6b6a63">Or copy this address: '
                f'<span style="word-break:break-all">{url}</span></p>'
            )
        else:
            parts.append(
                f'<p style="margin:0 0 16px">{"<br>".join(_inline(line) for line in lines)}</p>'
            )
    body = "".join(parts)
    title = html.escape(subject)
    name = html.escape(brand)
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{title}</title></head>"
        f'<body style="margin:0;padding:0;background:{CREAM}">'
        f'<div style="display:none;max-height:0;overflow:hidden">{title}</div>'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="background:{CREAM}"><tr><td align="center" style="padding:24px 12px">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="max-width:560px;background:#ffffff;border:1px solid {SAGE};border-radius:16px">'
        f'<tr><td style="padding:22px 24px 8px;font-family:Georgia,serif;font-size:20px;'
        f'color:{FOREST}">{name}</td></tr>'
        f'<tr><td style="padding:8px 24px 16px;font-family:-apple-system,Segoe UI,Roboto,'
        f'Helvetica,Arial,sans-serif;font-size:16px;line-height:1.55;color:{INK}">{body}</td></tr>'
        f'<tr><td style="padding:14px 24px 22px;border-top:1px solid {SAGE};font-family:Arial,'
        f'sans-serif;font-size:12px;color:#6b6a63">This is a service email about your account '
        f"or order. It is not a newsletter.</td></tr></table></td></tr></table></body></html>"
    )
