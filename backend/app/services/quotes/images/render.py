"""The Image Studio renderer (Pillow, bundled fonts, no external services).

``render(design, quote, size)`` returns a ``Rendered`` image or raises ``DoesNotFit``
when the text can't be set legibly inside the safe area: quote text and attribution are
never cut off or truncated. Output is deterministic (seeded textures, bundled fonts), so
the same design renders the same everywhere.

Fonts (SIL Open Font License, see app/assets/fonts/quotes/LICENSE-*): Fraunces and Inter
(the site's own typefaces, Latin subset), Crimson Text, and DejaVu Serif for characters
outside the Latin subsets (used automatically, with a warning).
"""

from __future__ import annotations

import io
import math
import random
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

FONT_DIR = Path(__file__).resolve().parents[3] / "assets" / "fonts"
QUOTE_FONTS = FONT_DIR / "quotes"
_LATIN_SUBSET = (
    (0x0000, 0x00FF),
    (0x0131, 0x0131),
    (0x0152, 0x0153),
    (0x02BB, 0x02BC),
    (0x02C6, 0x02C6),
    (0x02DA, 0x02DA),
    (0x02DC, 0x02DC),
    (0x0304, 0x0304),
    (0x0308, 0x0308),
    (0x0329, 0x0329),
    (0x2000, 0x206F),
    (0x20AC, 0x20AC),
    (0x2122, 0x2122),
    (0x2191, 0x2191),
    (0x2193, 0x2193),
    (0x2212, 0x2212),
    (0x2215, 0x2215),
    (0xFEFF, 0xFEFF),
    (0xFFFD, 0xFFFD),
)
# name -> (regular, italic, bold, variable, latin-subset only)
FONT_FILES = {
    "fraunces": (
        "quotes/fraunces-latin-wght-normal.woff2",
        "quotes/fraunces-latin-wght-italic.woff2",
        None,
        True,
        True,
    ),
    "inter": ("quotes/inter-latin-wght-normal.woff2", None, None, True, True),
    "crimson": (
        "quotes/CrimsonText-Regular.ttf",
        "quotes/CrimsonText-Italic.ttf",
        "quotes/CrimsonText-SemiBold.ttf",
        False,
        False,
    ),
    "dejavu": ("DejaVuSerif.ttf", None, "DejaVuSerif-Bold.ttf", False, False),
}
REF_W, REF_H = 1080, 1350
LEGIBLE_FRACTION = 0.024  # of the short side: smaller text is hard to read on phones


class DoesNotFit(Exception):
    """The text can't be set legibly in this layout (nothing is ever cut off)."""


@dataclass
class Rendered:
    image: Image.Image
    warnings: list[str] = field(default_factory=list)
    quote_size: int = 0

    def encode(self, fmt: str) -> tuple[bytes, str]:
        buf = io.BytesIO()
        img = self.image
        if fmt == "jpeg":
            img.convert("RGB").save(buf, "JPEG", quality=92, subsampling=0, progressive=True)
            return buf.getvalue(), "image/jpeg"
        if fmt == "webp":
            img.save(buf, "WEBP", quality=92, method=4)
            return buf.getvalue(), "image/webp"
        img.save(buf, "PNG", compress_level=6)
        return buf.getvalue(), "image/png"


# ---- fonts ------------------------------------------------------------------------------


def covers(text: str, font: str) -> bool:
    if not FONT_FILES[font][4]:
        return True
    for ch in text:
        cp = ord(ch)
        if ch.isspace():
            continue
        if not any(lo <= cp <= hi for lo, hi in _LATIN_SUBSET):
            return False
    return True


@lru_cache(maxsize=256)
def _font(name: str, size: int, weight: int, italic: bool) -> ImageFont.FreeTypeFont:
    regular, ital, bold, variable, _subset = FONT_FILES[name]
    path = regular
    if italic and ital:
        path = ital
    elif not variable and weight >= 600 and bold:
        path = bold
    font = ImageFont.truetype(str(FONT_DIR / path), size=max(6, size))
    if variable:
        try:
            axes = font.get_variation_axes()
            values = []
            for axis in axes:
                name_b = axis.get("name")
                if name_b in (b"Weight", "Weight"):
                    values.append(max(axis["minimum"], min(axis["maximum"], weight)))
                else:
                    values.append(axis.get("default", axis["minimum"]))
            font.set_variation_by_axes(values)
        except (OSError, AttributeError):  # pragma: no cover - FreeType without variations
            pass
    return font


def font_for(name: str, size: int, weight: int, italic: bool, text: str, warnings: list[str]):
    if not covers(text, name):
        msg = "Some characters aren't in the chosen font; DejaVu Serif was used for this text."
        if msg not in warnings:
            warnings.append(msg)
        name = "dejavu"
    return _font(name, int(size), int(weight), bool(italic))


# ---- colours and helpers --------------------------------------------------------------------


def rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgba(hex_color: str, alpha: float) -> tuple[int, int, int, int]:
    return (*rgb(hex_color), max(0, min(255, int(round(alpha * 255)))))


def luminance(color: tuple[int, int, int]) -> float:
    def ch(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = color
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _seed(*parts: Any) -> int:
    import hashlib

    return int.from_bytes(hashlib.sha256("|".join(map(str, parts)).encode()).digest()[:8], "big")


# ---- backgrounds ----------------------------------------------------------------------------


def _gradient(size, top, bottom) -> Image.Image:
    w, h = size
    grad = Image.linear_gradient("L").resize((w, h))
    return Image.composite(
        Image.new("RGB", size, rgb(bottom)), Image.new("RGB", size, rgb(top)), grad
    )


def _noise(size, seed, scale=4, blur=0.8) -> Image.Image:
    w, h = max(8, size[0] // scale), max(8, size[1] // scale)
    rnd = random.Random(seed)
    tile = Image.frombytes("L", (w, h), rnd.randbytes(w * h))
    if blur:
        tile = tile.filter(ImageFilter.GaussianBlur(blur))
    return tile.resize(size, Image.Resampling.BICUBIC)


def apply_texture(canvas: Image.Image, kind: str, strength: float, seed: int) -> Image.Image:
    if kind == "none" or strength <= 0:
        return canvas
    size = canvas.size
    if kind in ("paper", "grain", "vignette"):
        fine = _noise(size, seed, scale=2 if kind == "grain" else 3, blur=0.6)
        layer = ImageChops.soft_light(canvas, Image.merge("RGB", (fine, fine, fine)))
        canvas = Image.blend(canvas, layer, min(1.0, strength * (0.9 if kind == "grain" else 0.7)))
    if kind in ("paper", "vignette"):
        # Large soft mottling, like fibres in handmade paper.
        coarse = _noise(size, seed + 1, scale=40, blur=1.5)
        layer = ImageChops.soft_light(canvas, Image.merge("RGB", (coarse, coarse, coarse)))
        canvas = Image.blend(canvas, layer, min(1.0, strength * 0.5))
    if kind == "vignette":
        radial = Image.radial_gradient("L").resize(size, Image.Resampling.BICUBIC)
        dark = Image.new("RGB", size, (60, 45, 30))
        mask = radial.point(lambda v: int(min(255, max(0, (v - 110) * 1.2)) * strength * 0.55))
        canvas = Image.composite(dark, canvas, mask)
    if kind == "linen":
        w, h = size
        layer = Image.new("L", size, 128)
        draw = ImageDraw.Draw(layer)
        rnd = random.Random(seed)
        step = max(3, w // 360)
        for y in range(0, h, step):
            draw.line([(0, y), (w, y)], fill=128 + rnd.randint(-22, 22), width=1)
        for x in range(0, w, step):
            draw.line([(x, 0), (x, h)], fill=128 + rnd.randint(-18, 18), width=1)
        layer = layer.filter(ImageFilter.GaussianBlur(0.6))
        mixed = ImageChops.soft_light(canvas, Image.merge("RGB", (layer, layer, layer)))
        canvas = Image.blend(canvas, mixed, min(1.0, strength))
    return canvas


def load_media_image(media_id: int | None, max_side: int = 4000) -> Image.Image | None:
    """A Media Library image, decoded with the library's validation limits."""
    if not media_id:
        return None
    from ....extensions import db
    from ....media import processing
    from ....models import MediaAsset
    from ....storage import get_storage

    asset = db.session.get(MediaAsset, media_id)
    if asset is None or asset.status != "active":
        return None
    storage = get_storage()
    data = None
    for key, public in ((asset.original_key, False), (asset.storage_key, True)):
        if key:
            try:
                data = storage.read(key, public=public)
                break
            except (OSError, ValueError):
                continue
    if data is None:
        return None
    try:
        image, _mime = processing.open_validated(
            data, max_bytes=40 * 1024 * 1024, max_pixels=50_000_000, max_dimension=12_000
        )
    except processing.ImageRejected:
        return None
    image = image.convert("RGBA")
    image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    return image


def _fit(image: Image.Image, size, mode: str) -> Image.Image:
    w, h = size
    if mode == "contain":
        img = image.copy()
        img.thumbnail((w, h), Image.Resampling.LANCZOS)
        return img
    scale = max(w / image.width, h / image.height)
    resized = image.resize(
        (max(1, round(image.width * scale)), max(1, round(image.height * scale))),
        Image.Resampling.LANCZOS,
    )
    left, top = (resized.width - w) // 2, (resized.height - h) // 2
    return resized.crop((left, top, left + w, top + h))


# ---- illustrations ---------------------------------------------------------------------------


def _leaf(length: int, width: int, color, vein) -> Image.Image:
    """A pointed leaf (two curved edges meeting at the tip) with a central vein."""
    leaf = Image.new("RGBA", (max(2, length), max(2, width)), (0, 0, 0, 0))
    d = ImageDraw.Draw(leaf)
    top, bottom = [], []
    for i in range(25):
        t = i / 24
        x = t * (length - 1)
        half = math.sin(math.pi * t) ** 0.85 * (width - 1) / 2 * (1 - 0.25 * t)
        top.append((x, width / 2 - half))
        bottom.append((x, width / 2 + half))
    d.polygon(top + bottom[::-1], fill=color)
    d.line(
        [(length * 0.04, width / 2), (length * 0.9, width / 2)],
        fill=vein,
        width=max(1, width // 16),
    )
    return leaf


def _sprig(size: int, color, accent, seed: int) -> Image.Image:
    """A curved stem with alternating leaves, drawn at 2× then downsampled (antialiased)."""
    s = size * 2
    layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    rnd = random.Random(seed)
    pts = []
    for i in range(41):
        t = i / 40
        x = s * (0.15 + 0.7 * t)
        y = s * (0.85 - 0.7 * t) + math.sin(t * math.pi) * s * 0.08
        pts.append((x, y))
    d.line(pts, fill=color, width=max(3, s // 90), joint="curve")
    for i in range(2, 38, 4):
        x, y = pts[i]
        nx, ny = pts[i + 1]
        angle = math.degrees(math.atan2(-(ny - y), nx - x))
        side = 1 if (i // 5) % 2 else -1
        length = int(s * (0.22 + rnd.random() * 0.06) * (1 - i / 80))
        leaf = _leaf(length, int(length * 0.42), color if side > 0 else accent, (255, 255, 255, 80))
        rot = leaf.rotate(angle + side * 50, resample=Image.Resampling.BICUBIC, expand=True)
        layer.alpha_composite(
            rot, (int(x - rot.width / 2 + side * length * 0.25), int(y - rot.height / 2))
        )
    return layer.resize((size, size), Image.Resampling.LANCZOS)


def _sun(size: int, color) -> Image.Image:
    s = size * 2
    layer = Image.new("RGBA", (s, s // 2 + s // 10), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    cx, cy, r = s / 2, s / 2, s * 0.18
    d.pieslice([cx - r, cy - r, cx + r, cy + r], 180, 360, fill=color)
    for k in range(9):
        a = math.radians(180 + k * 22.5)
        d.line(
            [
                (cx + math.cos(a) * r * 1.35, cy + math.sin(a) * r * 1.35),
                (cx + math.cos(a) * r * 1.85, cy + math.sin(a) * r * 1.85),
            ],
            fill=color,
            width=max(2, s // 90),
        )
    return layer.resize((size, max(1, layer.height // 2)), Image.Resampling.LANCZOS)


def _wash(size, color, accent, seed: int) -> Image.Image:
    """Soft watercolour-like blobs (blurred, noisy edges)."""
    w, h = size
    layer = Image.new("RGBA", (w // 2, h // 2), (0, 0, 0, 0))
    rnd = random.Random(seed)
    for n in range(7):
        blob = Image.new("L", layer.size, 0)
        d = ImageDraw.Draw(blob)
        cx, cy = rnd.uniform(0, layer.width), rnd.uniform(layer.height * 0.45, layer.height)
        rx, ry = rnd.uniform(0.12, 0.3) * layer.width, rnd.uniform(0.08, 0.2) * layer.height
        d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=rnd.randint(120, 200))
        blob = blob.filter(ImageFilter.GaussianBlur(layer.width * 0.03))
        tint = Image.new("RGBA", layer.size, (*(color if n % 2 else accent), 255))
        tint.putalpha(blob)
        layer.alpha_composite(tint)
    return layer.resize(size, Image.Resampling.BICUBIC)


def _place(canvas_size, item_size, position: str, margin: int) -> tuple[int, int]:
    w, h = canvas_size
    iw, ih = item_size
    vertical, horizontal = position.split("-")
    x = {"left": margin, "center": (w - iw) // 2, "right": w - iw - margin}[horizontal]
    y = {"top": margin, "bottom": h - ih - margin}[vertical]
    return x, y


def draw_illustration(
    canvas: Image.Image, spec: dict[str, Any], seed: int, scale: float, margin: int
) -> Image.Image:
    kind = spec["kind"]
    if kind == "none" and not spec.get("image_id"):
        return canvas
    canvas = canvas.convert("RGBA")
    color = rgba(spec["color"], 1)
    accent = rgba(spec["accent"], 1)
    base = int(min(canvas.size) * 0.34 * spec["scale"])
    layers: list[tuple[Image.Image, tuple[int, int]]] = []
    if spec.get("image_id"):
        art = load_media_image(spec["image_id"], max_side=2000)
        if art is not None:
            art.thumbnail(
                (int(min(canvas.size) * 0.45 * spec["scale"]),) * 2, Image.Resampling.LANCZOS
            )
            layers.append((art, _place(canvas.size, art.size, spec["position"], margin)))
    elif kind == "sprig":
        art = _sprig(base, color, accent, seed)
        layers.append((art, _place(canvas.size, art.size, spec["position"], margin)))
    elif kind == "botanical_corner":
        art = _sprig(int(base * 1.2), color, accent, seed)
        layers.append((art, (margin // 2, canvas.height - art.height - margin // 2)))
        flipped = _sprig(int(base * 0.9), accent, color, seed + 7).transpose(
            Image.Transpose.ROTATE_180
        )
        layers.append((flipped, (canvas.width - flipped.width - margin // 2, margin // 2)))
    elif kind == "leaves":
        rnd = random.Random(seed)
        for n in range(3):
            length = int(base * (0.45 + 0.15 * n))
            leaf = _leaf(length, int(length * 0.4), color if n % 2 else accent, (255, 255, 255, 60))
            leaf = leaf.rotate(rnd.uniform(-60, 60), resample=Image.Resampling.BICUBIC, expand=True)
            x, y = _place(canvas.size, leaf.size, spec["position"], margin)
            layers.append((leaf, (x - n * length // 3, y - n * length // 4)))
    elif kind == "sun":
        art = _sun(base, color)
        layers.append((art, _place(canvas.size, art.size, spec["position"], margin)))
    elif kind == "wash":
        art = _wash(canvas.size, rgb(spec["color"]), rgb(spec["accent"]), seed)
        layers.append((art, (0, 0)))
        sprig = _sprig(int(base * 0.9), color, accent, seed + 3)
        layers.append((sprig, _place(canvas.size, sprig.size, spec["position"], margin)))
    elif kind == "divider":
        w = int(min(canvas.size) * 0.22 * spec["scale"])
        art = Image.new("RGBA", (w * 2, max(8, int(w * 0.16))), (0, 0, 0, 0))
        d = ImageDraw.Draw(art)
        mid = art.height // 2
        d.line([(0, mid), (w * 0.82, mid)], fill=color, width=max(2, w // 60))
        d.line([(w * 1.18, mid), (w * 2, mid)], fill=color, width=max(2, w // 60))
        r = art.height * 0.32
        d.polygon([(w - r, mid), (w, mid - r), (w + r, mid), (w, mid + r)], fill=color)
        art = art.resize((w, max(4, art.height // 2)), Image.Resampling.LANCZOS)
        layers.append((art, _place(canvas.size, art.size, spec["position"], int(margin * 1.6))))
    for art, (x, y) in layers:
        if spec["opacity"] < 1:
            alpha = art.getchannel("A").point(lambda v: int(v * spec["opacity"]))
            art = art.copy()
            art.putalpha(alpha)
        canvas.alpha_composite(art, (max(0, x), max(0, y)))
    return canvas


# ---- text --------------------------------------------------------------------------------


def _strip(word: str) -> str:
    return re.sub(r"[^\w']", "", unicodedata.normalize("NFKC", word).lower())


def _width(font, text: str, spacing: float) -> float:
    """Width as drawn: with letter spacing every character is placed on its own."""
    if not text:
        return 0.0
    if not spacing:
        return font.getlength(text)
    return sum(font.getlength(ch) for ch in text) + spacing * max(0, len(text) - 1)


def wrap(words: list[str], font, max_w: float, spacing: float) -> list[list[str]] | None:
    space = font.getlength(" ") + spacing
    lines: list[list[str]] = []
    current: list[str] = []
    current_w = 0.0
    for word in words:
        ww = _width(font, word, spacing)
        if ww > max_w:
            return None  # a single word wider than the area: smaller size needed
        if current and current_w + space + ww > max_w:
            lines.append(current)
            current, current_w = [word], ww
        else:
            current_w = ww if not current else current_w + space + ww
            current.append(word)
    if current:
        lines.append(current)
    return lines


def _draw_text(draw, xy, text, font, fill, spacing):
    x, y = xy
    if not spacing:
        draw.text((x, y), text, font=font, fill=fill, anchor="ls")
        return
    for ch in text:
        draw.text((x, y), ch, font=font, fill=fill, anchor="ls")
        x += font.getlength(ch) + spacing


@dataclass
class Block:
    lines: list[list[str]]
    font: Any
    size: int
    line_h: float
    spacing: float
    widths: list[float]

    @property
    def height(self) -> float:
        return self.line_h * len(self.lines)


def layout_text(
    text: str,
    spec: dict[str, Any],
    box_w: float,
    box_h: float,
    scale: float,
    reserve: float,
    warnings: list[str],
) -> Block:
    if spec.get("uppercase"):
        text = text.upper()
    words = text.split()
    hi = max(1, int(spec["size"] * scale))
    lo = max(1, int(spec["min_size"] * scale))
    best = None
    size = hi
    while size >= lo:
        font = font_for(spec["font"], size, spec["weight"], spec["italic"], text, warnings)
        spacing = spec["letter_spacing"] * scale
        line_h = size * spec["line_height"]
        lines = wrap(words, font, box_w, spacing)
        if lines is not None and line_h * len(lines) + reserve <= box_h:
            best = Block(
                lines,
                font,
                size,
                line_h,
                spacing,
                [_width(font, " ".join(ln), spacing) for ln in lines],
            )
            break
        size -= max(1, size // 40)
    if best is None:
        raise DoesNotFit(
            "The text doesn't fit legibly in this layout (minimum size "
            f"{spec['min_size']} px). Choose a larger format, a larger text area, a smaller "
            "minimum size, or shorten the quote."
        )
    return best


def draw_block(
    draw,
    block: Block,
    box: tuple[float, float, float, float],
    align: str,
    top: float,
    fill,
    highlight: set[str],
    highlight_fill,
):
    x0, _y0, bw, _bh = box
    ascent = block.font.getmetrics()[0]
    y = top + ascent + (block.line_h - block.size) / 2
    space = block.font.getlength(" ") + block.spacing
    for line, lw in zip(block.lines, block.widths, strict=True):
        if align == "left":
            x = x0
        elif align == "right":
            x = x0 + bw - lw
        else:
            x = x0 + (bw - lw) / 2
        for word in line:
            color = highlight_fill if highlight and _strip(word) in highlight else fill
            _draw_text(draw, (x, y), word, block.font, color, block.spacing)
            x += _width(block.font, word, block.spacing) + space
        y += block.line_h


def date_label(day: date) -> str:
    return f"{day.strftime('%A')}, {day.day} {day.strftime('%B %Y')}"


# ---- render --------------------------------------------------------------------------------


def render(
    design: dict[str, Any],
    text: str,
    attribution: str | None,
    size: tuple[int, int],
    *,
    day: date | None = None,
    guides: bool = False,
    seed_key: str = "",
) -> Rendered:
    W, H = size
    warnings: list[str] = []
    scale = math.sqrt(W * H / (REF_W * REF_H))
    edge = min(W, H) / REF_W
    seed = _seed(seed_key or text, W, H)
    bg = design["background"]
    # Background colour or gradient, then an optional photograph and overlay.
    canvas = (
        _gradient((W, H), bg["color"], bg["gradient_to"])
        if bg["gradient_to"]
        else Image.new("RGB", (W, H), rgb(bg["color"]))
    )
    photo = load_media_image(bg["image_id"]) if bg["image_id"] else None
    if bg["image_id"] and photo is None:
        warnings.append("The background image couldn't be loaded; the background colour was used.")
    if photo is not None:
        fitted = _fit(photo, (W, H), bg["image_fit"]).convert("RGBA")
        base = canvas.convert("RGBA")
        base.alpha_composite(fitted, ((W - fitted.width) // 2, (H - fitted.height) // 2))
        canvas = base.convert("RGB")
    canvas = apply_texture(canvas, bg["texture"], bg["texture_strength"], seed)
    if bg["overlay_opacity"] > 0:
        canvas = Image.blend(
            canvas, Image.new("RGB", (W, H), rgb(bg["overlay_color"])), bg["overlay_opacity"]
        )
    layout = design["layout"]
    margin = int(min(W, H) * layout["safe_area"])
    canvas = draw_illustration(canvas, design["illustration"], seed, scale, margin).convert("RGBA")
    q = design["quote"]
    box = (W * q["x"], H * q["y"], W * q["w"], H * q["h"])
    # Keep the text inside the safe area.
    x0 = max(box[0], margin)
    y0 = max(box[1], margin)
    x1 = min(box[0] + box[2], W - margin)
    y1 = min(box[1] + box[3], H - margin)
    box = (x0, y0, x1 - x0, y1 - y0)
    if layout["panel"]:
        pad = min(W, H) * 0.05
        panel = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(panel).rounded_rectangle(
            [box[0] - pad, box[1] - pad, box[0] + box[2] + pad, box[1] + box[3] + pad],
            radius=int(layout["panel_radius"] * edge),
            fill=rgba(layout["panel_color"], layout["panel_opacity"]),
        )
        canvas.alpha_composite(panel)
    draw = ImageDraw.Draw(canvas)
    border = design["border"]
    if border["width"]:
        bw = max(1, int(border["width"] * edge))
        inset = int(border["inset"] * edge)
        draw.rectangle(
            [inset, inset, W - inset - 1, H - inset - 1], outline=rgb(border["color"]), width=bw
        )
        if border["double"]:
            gap = bw * 3
            draw.rectangle(
                [inset + gap, inset + gap, W - inset - gap - 1, H - inset - gap - 1],
                outline=rgb(border["color"]),
                width=max(1, bw // 2),
            )
    # Heading (and date) above the text area.
    head = design["heading"]
    head_text = head["text"]
    if head["show_date"]:
        head_text = (
            f"{head_text} · {date_label(day or date.today())}"
            if head_text
            else date_label(day or date.today())
        )
    if head_text:
        label = head_text.upper() if head["uppercase"] else head_text
        hsize = int(head["size"] * scale)
        while True:  # a heading may shrink (to half its size) but is never cut
            hfont = font_for(head["font"], hsize, head["weight"], False, label, warnings)
            hspacing = head["letter_spacing"] * scale * hsize / max(1, int(head["size"] * scale))
            hw = _width(hfont, label, hspacing)
            if hw <= W - 2 * margin:
                break
            if hsize <= head["size"] * scale * 0.5:
                raise DoesNotFit("The heading is too long for this size; shorten it.")
            hsize -= 1
        hy = max(margin + hfont.getmetrics()[0], box[1] - hfont.size * 0.9)
        _draw_text(draw, ((W - hw) / 2, hy), label, hfont, rgb(head["color"]), hspacing)
    # Attribution (measured first so the quote leaves room for it).
    attr = design["attribution"]
    attr_block = None
    reserve = 0.0
    if attr["show"] and attribution:
        label = f"{attr['prefix']}{attribution}" if attr["prefix"] else attribution
        if attr["uppercase"]:
            label = label.upper()
        a_spec = {
            **attr,
            "italic": False,
            "line_height": 1.25,
            "min_size": max(12, int(attr["size"] * 0.7)),
            "uppercase": False,
        }
        attr_block = layout_text(label, a_spec, box[2], H, scale, 0, warnings)
        if len(attr_block.lines) > 2:
            raise DoesNotFit("The attribution is too long for this layout; it was not shortened.")
        if attr["position"] == "below":
            reserve = attr_block.height + attr["gap"] * attr_block.size
    text = text.strip()
    if q["marks"] and not re.match(r'^["“‘\']', text):
        text = f"“{text}”"
    block = layout_text(text, q, box[2], box[3], scale, reserve, warnings)
    total = block.height + reserve
    if q["valign"] == "top":
        top = box[1]
    elif q["valign"] == "bottom":
        top = box[1] + box[3] - total
    else:
        top = box[1] + (box[3] - total) / 2
    highlight = {_strip(w) for w in q["highlight_words"]}
    draw_block(
        draw, block, box, q["align"], top, rgb(q["color"]), highlight, rgb(q["highlight_color"])
    )
    if attr_block is not None:
        if attr["position"] == "below":
            atop = top + block.height + attr["gap"] * attr_block.size
        else:
            atop = (
                H
                - margin
                - attr_block.height
                - (min(W, H) * 0.06 if design["branding"]["show"] else 0)
            )
        draw_block(draw, attr_block, box, q["align"], atop, rgb(attr["color"]), set(), None)
    # Branding: logo or wordmark.
    brand = design["branding"]
    if brand["show"]:
        logo = (
            load_media_image(brand["logo_image_id"], max_side=1200)
            if brand["logo_image_id"]
            else None
        )
        alpha = 0.18 if brand["watermark"] else brand["opacity"]
        if logo is not None:
            target_h = int(brand["size"] * scale * 2.2)
            logo = logo.resize(
                (max(1, int(logo.width * target_h / logo.height)), target_h),
                Image.Resampling.LANCZOS,
            )
            if alpha < 1:
                logo.putalpha(logo.getchannel("A").point(lambda v: int(v * alpha)))
            canvas.alpha_composite(logo, _place((W, H), logo.size, brand["position"], margin))
        elif brand["text"]:
            label = brand["text"].upper() if brand["uppercase"] else brand["text"]
            bfont = font_for("inter", int(brand["size"] * scale), 600, False, label, warnings)
            bsp = brand["letter_spacing"] * scale
            tw = _width(bfont, label, bsp)
            bh = bfont.size
            layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            x, y = _place((W, H), (int(tw), bh), brand["position"], margin)
            _draw_text(
                ImageDraw.Draw(layer),
                (x, y + bfont.getmetrics()[0]),
                label,
                bfont,
                rgba(brand["color"], alpha),
                bsp,
            )
            canvas.alpha_composite(layer)
    # Legibility checks (warnings, shown before export).
    if block.size < min(W, H) * LEGIBLE_FRACTION:
        warnings.append(
            f"The quote is set at {block.size} px, which may be hard to read on phones; "
            "consider a shorter quote or a taller format."
        )
    if photo is None:
        bg_rgb = rgb(bg["color"])
        if contrast(bg_rgb, rgb(q["color"])) < 4.5 and not layout["panel"]:
            warnings.append("Low contrast between the text and the background colour.")
    if guides:
        guide = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        g = ImageDraw.Draw(guide)
        g.rectangle([margin, margin, W - margin, H - margin], outline=(220, 60, 60, 160), width=2)
        g.rectangle(
            [box[0], box[1], box[0] + box[2], box[1] + box[3]], outline=(60, 120, 220, 160), width=2
        )
        canvas.alpha_composite(guide)
    return Rendered(canvas.convert("RGB"), warnings, block.size)


SAMPLES = {
    "short": ("Small steps still move you forward.", "Think Positive Always"),
    "medium": (
        "You don't have to see the whole road to take the next honest step. Begin "
        "where you are, with what you have.",
        "Think Positive Always",
    ),
    "long": (
        "Some seasons ask you to grow quietly. You rest, you repair what was tired, "
        "you learn which voices to keep and which to let go. Nothing about that is "
        "wasted: the roots you grow when no one is watching are the ones that hold "
        "you when the wind comes.",
        "Think Positive Always",
    ),
}
