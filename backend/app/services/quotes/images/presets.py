"""Image Studio designs: the validated settings schema, built-in presets and sizes.

A design is plain data (colours, numbers, choices, Media Library ids). It is validated
against ``SCHEMA`` — unknown keys are rejected, numbers are clamped to ranges, colours
must be ``#RRGGBB`` — and rendered by ``render.py`` with bundled fonts only. Nothing in a
design is ever executed or interpreted as markup, and no font files can be uploaded.
"""

from __future__ import annotations

import copy
import re
from typing import Any

from ....utils.errors import ValidationError

_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")

FONTS = {
    "fraunces": "Fraunces (serif)",
    "crimson": "Crimson Text (serif)",
    "inter": "Inter (sans-serif)",
    "dejavu": "DejaVu Serif (wide language support)",
}
TEXTURES = ("none", "paper", "linen", "grain", "vignette")
ILLUSTRATIONS = ("none", "sprig", "botanical_corner", "leaves", "sun", "wash", "divider")
POSITIONS = ("top-left", "top-center", "top-right", "bottom-left", "bottom-center", "bottom-right")
ALIGNS = ("left", "center", "right")
VALIGNS = ("top", "center", "bottom")
FITS = ("cover", "contain")

SIZES: dict[str, tuple[int, int, str]] = {
    "portrait": (1080, 1350, "Portrait post 1080 × 1350"),
    "square": (1080, 1080, "Square post 1080 × 1080"),
    "pinterest": (1000, 1500, "Pinterest 1000 × 1500"),
    "story": (1080, 1920, "Story 1080 × 1920"),
    "landscape": (1200, 630, "Social / website preview 1200 × 630"),
}
FORMATS = ("png", "jpeg", "webp")
MIN_SIDE, MAX_SIDE, MAX_PIXELS = 320, 3000, 6_000_000
_CUSTOM = re.compile(r"^custom-(\d{3,4})x(\d{3,4})$")


def size_of(key: str) -> tuple[int, int]:
    if key in SIZES:
        return SIZES[key][0], SIZES[key][1]
    match = _CUSTOM.match(key or "")
    if not match:
        raise ValidationError(f"Unknown size: {key}. Use a preset or custom-WIDTHxHEIGHT.")
    w, h = int(match[1]), int(match[2])
    if not (MIN_SIDE <= w <= MAX_SIDE and MIN_SIDE <= h <= MAX_SIDE) or w * h > MAX_PIXELS:
        raise ValidationError(
            f"Custom sizes: each side {MIN_SIDE}–{MAX_SIDE} px and at most "
            f"{MAX_PIXELS // 1_000_000} megapixels."
        )
    return w, h


# ---- schema -------------------------------------------------------------------------------
# (type, default/constraint): "color", ("num", lo, hi), ("int", lo, hi), ("enum", choices),
# "bool", ("str", max_len), "media".

SCHEMA: dict[str, dict[str, Any]] = {
    "background": {
        "color": "color",
        "gradient_to": "color?",
        "image_id": "media",
        "image_fit": ("enum", FITS),
        "overlay_color": "color",
        "overlay_opacity": ("num", 0, 0.9),
        "texture": ("enum", TEXTURES),
        "texture_strength": ("num", 0, 1),
    },
    "border": {
        "color": "color",
        "width": ("int", 0, 40),
        "inset": ("int", 0, 200),
        "double": "bool",
    },
    "illustration": {
        "kind": ("enum", ILLUSTRATIONS),
        "color": "color",
        "accent": "color",
        "opacity": ("num", 0, 1),
        "position": ("enum", POSITIONS),
        "scale": ("num", 0.3, 2.5),
        "image_id": "media",
    },
    "quote": {
        "font": ("enum", tuple(FONTS)),
        "weight": ("int", 200, 800),
        "italic": "bool",
        "size": ("int", 24, 160),
        "min_size": ("int", 16, 120),
        "line_height": ("num", 1.0, 2.0),
        "letter_spacing": ("num", -2, 12),
        "align": ("enum", ALIGNS),
        "valign": ("enum", VALIGNS),
        "color": "color",
        "x": ("num", 0, 0.9),
        "y": ("num", 0, 0.9),
        "w": ("num", 0.1, 1),
        "h": ("num", 0.1, 1),
        "marks": "bool",
        "uppercase": "bool",
        "highlight_words": ("list", 12, 40),
        "highlight_color": "color",
    },
    "attribution": {
        "show": "bool",
        "font": ("enum", tuple(FONTS)),
        "weight": ("int", 200, 800),
        "size": ("int", 12, 80),
        "color": "color",
        "uppercase": "bool",
        "letter_spacing": ("num", 0, 12),
        "prefix": ("str", 4),
        "position": ("enum", ("below", "bottom")),
        "gap": ("num", 0.2, 3),
    },
    "heading": {
        "text": ("str", 60),
        "font": ("enum", tuple(FONTS)),
        "weight": ("int", 200, 800),
        "size": ("int", 12, 90),
        "color": "color",
        "uppercase": "bool",
        "letter_spacing": ("num", 0, 14),
        "show_date": "bool",
    },
    "branding": {
        "show": "bool",
        "text": ("str", 60),
        "logo_image_id": "media",
        "position": ("enum", POSITIONS),
        "size": ("int", 10, 60),
        "color": "color",
        "opacity": ("num", 0.1, 1),
        "watermark": "bool",
        "uppercase": "bool",
        "letter_spacing": ("num", 0, 12),
    },
    "layout": {
        "safe_area": ("num", 0.02, 0.2),
        "panel": "bool",
        "panel_color": "color",
        "panel_opacity": ("num", 0, 1),
        "panel_radius": ("int", 0, 80),
    },
}


def _base() -> dict[str, Any]:
    return {
        "background": {
            "color": "#F6F1E7",
            "gradient_to": None,
            "image_id": None,
            "image_fit": "cover",
            "overlay_color": "#000000",
            "overlay_opacity": 0.0,
            "texture": "paper",
            "texture_strength": 0.35,
        },
        "border": {"color": "#2E2E2B", "width": 3, "inset": 40, "double": False},
        "illustration": {
            "kind": "none",
            "color": "#7C9070",
            "accent": "#C9B48A",
            "opacity": 0.9,
            "position": "bottom-right",
            "scale": 1.0,
            "image_id": None,
        },
        "quote": {
            "font": "fraunces",
            "weight": 420,
            "italic": False,
            "size": 72,
            "min_size": 30,
            "line_height": 1.28,
            "letter_spacing": 0,
            "align": "center",
            "valign": "center",
            "color": "#2E2E2B",
            "x": 0.12,
            "y": 0.16,
            "w": 0.76,
            "h": 0.58,
            "marks": True,
            "uppercase": False,
            "highlight_words": [],
            "highlight_color": "#5F7A55",
        },
        "attribution": {
            "show": True,
            "font": "inter",
            "weight": 500,
            "size": 26,
            "color": "#5C5A55",
            "uppercase": True,
            "letter_spacing": 3,
            "prefix": "— ",
            "position": "below",
            "gap": 1.1,
        },
        "heading": {
            "text": "",
            "font": "inter",
            "weight": 600,
            "size": 26,
            "color": "#5F7A55",
            "uppercase": True,
            "letter_spacing": 6,
            "show_date": False,
        },
        "branding": {
            "show": True,
            "text": "Think Positive Always",
            "logo_image_id": None,
            "position": "bottom-center",
            "size": 22,
            "color": "#5F7A55",
            "opacity": 1.0,
            "watermark": False,
            "uppercase": True,
            "letter_spacing": 4,
        },
        "layout": {
            "safe_area": 0.06,
            "panel": False,
            "panel_color": "#FFFFFF",
            "panel_opacity": 0.85,
            "panel_radius": 24,
        },
    }


def _merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for group, values in patch.items():
        out[group] = {**out.get(group, {}), **values}
    return out


PRESETS: dict[str, dict[str, Any]] = {
    "classic": {
        "label": "Classic TPA editorial",
        "description": "Textured cream paper, a thin dark border, elegant serif type "
        "and a small sage sprig.",
        "design": _merge(_base(), {"illustration": {"kind": "sprig", "scale": 0.8}}),
    },
    "minimal_white": {
        "label": "Minimal white",
        "description": "Clean white background, large charcoal text, a small brand mark.",
        "design": _merge(
            _base(),
            {
                "background": {"color": "#FFFFFF", "texture": "none"},
                "border": {"width": 0},
                "quote": {
                    "font": "inter",
                    "weight": 500,
                    "size": 74,
                    "line_height": 1.22,
                    "marks": False,
                    "align": "left",
                    "x": 0.1,
                    "w": 0.8,
                },
                "attribution": {"color": "#6B6B6B"},
                "branding": {
                    "position": "bottom-left",
                    "size": 18,
                    "color": "#2E2E2B",
                    "opacity": 0.7,
                },
            },
        ),
    },
    "sage_botanical": {
        "label": "Sage botanical",
        "description": "Soft sage palette with a minimal botanical corner illustration.",
        "design": _merge(
            _base(),
            {
                "background": {"color": "#E4EADF", "texture": "grain", "texture_strength": 0.25},
                "border": {"width": 0},
                "illustration": {
                    "kind": "botanical_corner",
                    "color": "#6E8463",
                    "accent": "#A8B89C",
                    "opacity": 0.85,
                },
                "quote": {"color": "#2F3A2B", "italic": True, "weight": 380},
                "attribution": {"color": "#4E5F46"},
                "branding": {"color": "#4E5F46"},
            },
        ),
    },
    "warm_vintage": {
        "label": "Warm vintage",
        "description": "Parchment with a subtle paper texture, a soft vignette and "
        "warm neutral accents.",
        "design": _merge(
            _base(),
            {
                "background": {"color": "#EFE3CC", "texture": "vignette", "texture_strength": 0.55},
                "border": {"color": "#8B6F4E", "width": 2, "inset": 34, "double": True},
                "illustration": {
                    "kind": "divider",
                    "color": "#8B6F4E",
                    "position": "bottom-center",
                },
                "quote": {"font": "crimson", "weight": 400, "color": "#3E3326", "size": 76},
                "attribution": {
                    "font": "crimson",
                    "uppercase": False,
                    "letter_spacing": 0.5,
                    "color": "#6B5640",
                    "size": 30,
                },
                "branding": {"color": "#6B5640"},
            },
        ),
    },
    "dark_luxury": {
        "label": "Dark luxury",
        "description": "Deep forest green with cream and soft gold type.",
        "design": _merge(
            _base(),
            {
                "background": {
                    "color": "#1F2B24",
                    "gradient_to": "#141B17",
                    "texture": "grain",
                    "texture_strength": 0.2,
                },
                "border": {"color": "#C9B48A", "width": 2, "inset": 44},
                "quote": {"color": "#F3EBDD", "weight": 360},
                "attribution": {"color": "#C9B48A"},
                "branding": {"color": "#C9B48A"},
                "illustration": {"kind": "none"},
            },
        ),
    },
    "soft_blush": {
        "label": "Soft blush",
        "description": "Muted blush and warm neutrals, refined type and a delicate sprig.",
        "design": _merge(
            _base(),
            {
                "background": {"color": "#F3E3DE", "texture": "paper", "texture_strength": 0.25},
                "border": {"width": 0},
                "illustration": {
                    "kind": "sprig",
                    "color": "#B98B82",
                    "accent": "#D9B7AE",
                    "position": "top-right",
                    "scale": 0.7,
                },
                "quote": {"color": "#4A3733", "italic": True},
                "attribution": {"color": "#8A6760"},
                "branding": {"color": "#8A6760"},
            },
        ),
    },
    "illustrated": {
        "label": "Illustrated inspiration",
        "description": "Soft watercolour-style wash and leaves (or your own uploaded "
        "artwork) with readable text.",
        "design": _merge(
            _base(),
            {
                "background": {"color": "#F8F3EA", "texture": "paper", "texture_strength": 0.3},
                "border": {"width": 0},
                "illustration": {
                    "kind": "wash",
                    "color": "#9DB38F",
                    "accent": "#E2C9A2",
                    "opacity": 0.7,
                    "position": "bottom-left",
                    "scale": 1.2,
                },
                "layout": {"panel": True, "panel_color": "#FFFDF8", "panel_opacity": 0.72},
            },
        ),
    },
    "photographic": {
        "label": "Photographic editorial",
        "description": "Your licensed photograph with an adjustable overlay behind the text.",
        "design": _merge(
            _base(),
            {
                "background": {
                    "color": "#2F3A33",
                    "gradient_to": "#1C2420",
                    "texture": "none",
                    "overlay_opacity": 0.45,
                },
                "border": {"width": 0},
                "quote": {"color": "#FFFFFF", "weight": 460},
                "attribution": {"color": "#F0E9DC"},
                "branding": {"color": "#F0E9DC"},
            },
        ),
    },
    "bold_typography": {
        "label": "Bold typography",
        "description": "A large, high-contrast statement for social feeds.",
        "design": _merge(
            _base(),
            {
                "background": {"color": "#2E2E2B", "texture": "none"},
                "border": {"width": 0},
                "quote": {
                    "font": "inter",
                    "weight": 750,
                    "size": 110,
                    "line_height": 1.08,
                    "letter_spacing": -1,
                    "marks": False,
                    "align": "left",
                    "uppercase": False,
                    "color": "#F6F1E7",
                    "x": 0.09,
                    "w": 0.82,
                    "highlight_color": "#B8CBA8",
                },
                "attribution": {"color": "#B8CBA8"},
                "branding": {"color": "#F6F1E7", "position": "bottom-left"},
            },
        ),
    },
    "daily_reminder": {
        "label": "Daily reminder",
        "description": "A compact heading, a short message, an optional date and subtle branding.",
        "design": _merge(
            _base(),
            {
                "background": {"color": "#F6F1E7", "texture": "paper", "texture_strength": 0.25},
                "border": {"width": 0},
                "heading": {"text": "Today's reminder", "show_date": True},
                "illustration": {
                    "kind": "sun",
                    "color": "#D6B26E",
                    "position": "top-center",
                    "scale": 0.6,
                },
                "quote": {"size": 66, "marks": False, "y": 0.26, "h": 0.5},
                "attribution": {"show": False},
                "branding": {"size": 18, "opacity": 0.8},
            },
        ),
    },
    "affirmation_card": {
        "label": "Affirmation card",
        "description": "A soft sage card with a light inner panel for affirmations.",
        "design": _merge(
            _base(),
            {
                "background": {"color": "#C9D5C0", "texture": "grain", "texture_strength": 0.2},
                "border": {"width": 0},
                "layout": {
                    "panel": True,
                    "panel_color": "#FBF8F1",
                    "panel_opacity": 0.95,
                    "panel_radius": 36,
                },
                "heading": {"text": "I am", "color": "#6E8463"},
                "quote": {"marks": False, "italic": True, "y": 0.24, "h": 0.5},
                "attribution": {"show": False},
            },
        ),
    },
    "journal_prompt": {
        "label": "Journal prompt",
        "description": "Linen-textured paper with a heading for reflection prompts.",
        "design": _merge(
            _base(),
            {
                "background": {"color": "#F4EFE4", "texture": "linen", "texture_strength": 0.4},
                "border": {"color": "#7C9070", "width": 2},
                "heading": {"text": "Journal prompt"},
                "quote": {
                    "font": "crimson",
                    "marks": False,
                    "align": "left",
                    "x": 0.14,
                    "w": 0.72,
                    "y": 0.26,
                    "h": 0.5,
                    "size": 68,
                },
                "attribution": {"show": False},
                "illustration": {"kind": "leaves", "position": "bottom-right", "scale": 0.7},
            },
        ),
    },
}


def preset_list() -> list[dict[str, Any]]:
    return [
        {
            "key": k,
            "label": v["label"],
            "description": v["description"],
            "design": copy.deepcopy(v["design"]),
        }
        for k, v in PRESETS.items()
    ]


def validate(design: Any, *, base_preset: str = "classic") -> tuple[dict[str, Any], list[str]]:
    """A complete, validated design (missing values come from the preset)."""
    if base_preset not in PRESETS:
        raise ValidationError(details={"preset": ["Unknown preset."]})
    if design is None:
        design = {}
    if not isinstance(design, dict):
        raise ValidationError(details={"design": ["The design must be an object."]})
    out = copy.deepcopy(PRESETS[base_preset]["design"])
    errors: list[str] = []
    for group, values in design.items():
        if group not in SCHEMA:
            errors.append(f"Unknown setting group: {group}.")
            continue
        if not isinstance(values, dict):
            errors.append(f"{group} must be an object.")
            continue
        for key, value in values.items():
            spec = SCHEMA[group].get(key)
            label = f"{group}.{key}"
            if spec is None:
                errors.append(f"Unknown setting: {label}.")
                continue
            try:
                out[group][key] = _check(spec, value, label)
            except ValueError as exc:
                errors.append(str(exc))
    if out["quote"]["min_size"] > out["quote"]["size"]:
        out["quote"]["min_size"] = out["quote"]["size"]
    if out["quote"]["x"] + out["quote"]["w"] > 1.0 or out["quote"]["y"] + out["quote"]["h"] > 1.0:
        errors.append("The text area must stay inside the image.")
    if errors:
        raise ValidationError("Some design settings are invalid.", details={"design": errors})
    warnings = []
    if out["background"]["image_id"] and out["background"]["overlay_opacity"] < 0.25:
        warnings.append(
            "Text over a photograph usually needs an overlay of at least 25% for contrast."
        )
    return out, warnings


def _check(spec: Any, value: Any, label: str) -> Any:
    if spec == "color":
        if not isinstance(value, str) or not _COLOR.match(value):
            raise ValueError(f"{label}: use a colour like #2E2E2B.")
        return value.upper()
    if spec == "color?":
        if value in (None, ""):
            return None
        return _check("color", value, label)
    if spec == "bool":
        if not isinstance(value, bool):
            raise ValueError(f"{label}: true or false.")
        return value
    if spec == "media":
        if value in (None, ""):
            return None
        from ....extensions import db
        from ....models import MediaAsset

        asset = (
            db.session.get(MediaAsset, value)
            if isinstance(value, int) and not isinstance(value, bool)
            else None
        )
        if asset is None or asset.status != "active":
            raise ValueError(f"{label}: choose an active image from the Media Library.")
        return value
    kind = spec[0]
    if kind in ("num", "int"):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{label}: a number.")
        lo, hi = spec[1], spec[2]
        if not lo <= value <= hi:
            raise ValueError(f"{label}: between {lo} and {hi}.")
        return int(round(value)) if kind == "int" else round(float(value), 4)
    if kind == "enum":
        if value not in spec[1]:
            raise ValueError(f"{label}: one of {', '.join(spec[1])}.")
        return value
    if kind == "str":
        if not isinstance(value, str) or len(value) > spec[1]:
            raise ValueError(f"{label}: text of at most {spec[1]} characters.")
        if any(ord(c) < 32 for c in value) or "<" in value:
            raise ValueError(f"{label}: plain text only.")
        return value.strip() if spec[1] > 4 else value
    if kind == "list":
        if not isinstance(value, list) or len(value) > spec[1]:
            raise ValueError(f"{label}: a list of at most {spec[1]} words.")
        words = []
        for word in value:
            if not isinstance(word, str) or not 0 < len(word.strip()) <= spec[2] or "<" in word:
                raise ValueError(f"{label}: words of at most {spec[2]} characters.")
            words.append(word.strip())
        return words
    raise ValueError(f"{label}: unsupported.")  # pragma: no cover
