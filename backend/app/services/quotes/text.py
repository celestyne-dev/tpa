"""Quote text helpers: normalisation, duplicate fingerprints, near-duplicate hashes, slugs.

- ``normalise`` ignores case, accents, punctuation, quotation-mark styles and whitespace,
  so "Be kind." and “be  kind” compare equal (exact duplicates).
- ``fingerprint`` is the SHA-256 of the normalised text (indexed column).
- ``simhash`` is a 64-bit SimHash of word bigrams: quotes whose hashes differ in only a
  few bits are *potential* near-duplicates. They are reported for editorial review and
  never merged or deleted automatically.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata

_SPACE = re.compile(r"\s+")
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
_QUOTE_MARKS = str.maketrans(
    {"“": '"', "”": '"', "„": '"', "«": '"', "»": '"', "‘": "'", "’": "'", "‚": "'", "`": "'"}
)
NEAR_DISTANCE = 10  # bits of 64: one changed word in a short quote is ~9; unrelated ~32
_MASK = (1 << 64) - 1


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").translate(_QUOTE_MARKS)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = _PUNCT.sub(" ", text.lower().replace("_", " "))
    return _SPACE.sub(" ", text).strip()


def fingerprint(text: str) -> str:
    return hashlib.sha256(normalise(text).encode("utf-8")).hexdigest()


def _features(norm: str) -> list[str]:
    words = norm.split()
    if len(words) < 2:
        return words
    return [f"{a} {b}" for a, b in zip(words, words[1:], strict=False)] + words


def simhash(text: str) -> int:
    """Signed 64-bit SimHash (stored in a BIGINT column)."""
    norm = normalise(text)
    weights = [0] * 64
    for feature in _features(norm):
        h = int.from_bytes(hashlib.blake2b(feature.encode(), digest_size=8).digest(), "big")
        for bit in range(64):
            weights[bit] += 1 if h >> bit & 1 else -1
    value = sum(1 << bit for bit in range(64) if weights[bit] > 0)
    return value - (1 << 64) if value >= 1 << 63 else value


def distance(a: int, b: int) -> int:
    return ((a ^ b) & _MASK).bit_count()


def tidy(text: str) -> str:
    """Trim whitespace and surrounding quotation marks; keep the wording exactly."""
    text = _SPACE.sub(" ", (text or "").replace("\u00a0", " ")).strip()
    pairs = (('"', '"'), ("“", "”"), ("'", "'"), ("‘", "’"), ("«", "»"))
    for left, right in pairs:
        if len(text) > 2 and text.startswith(left) and text.endswith(right):
            inner = text[1:-1].strip()
            if left not in inner and right not in inner:
                text = inner
    return text


def slug_base(text: str, title: str = "") -> str:
    from ...utils.validation import slugify

    words = slugify(title or text).split("-")
    return "-".join(words[:8]).strip("-")[:80] or "quote"
