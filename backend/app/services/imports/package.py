"""Reading content packages safely: text, Markdown with YAML front matter, JSON and ZIP.

Everything here is defensive. A package is untrusted input written by people or by AI
tools, so:

- sizes are bounded before anything is decoded (package, each file, total uncompressed
  size, number of entries, compression ratio);
- ZIP member names must be plain relative paths: no absolute paths, ``..``, backslashes,
  drive letters, control characters, symlinks or case-insensitive duplicates;
- YAML is parsed with the safe loader only, and anchors/aliases are refused (they allow
  "billion laughs" expansion even in safe mode); documents must be small mappings;
- text must be UTF-8.
"""

from __future__ import annotations

import io
import json
import posixpath
import re
import stat
import unicodedata
import zipfile
from dataclasses import dataclass, field
from typing import Any

import yaml

from ...utils.errors import ValidationError

MAX_PACKAGE_BYTES = 25 * 1024 * 1024
MAX_TEXT_BYTES = 1024 * 1024  # one Markdown / JSON / YAML document
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_FILE_BYTES = 200 * 1024 * 1024  # protected downloads inside product packages
MAX_ENTRIES = 500
MAX_UNCOMPRESSED_BYTES = 250 * 1024 * 1024
MAX_RATIO = 200  # per entry; text compresses well, bombs compress absurdly well
MAX_YAML_BYTES = 128 * 1024
MAX_DEPTH = 12

IGNORED_PREFIXES = ("__MACOSX/",)
IGNORED_NAMES = (".DS_Store", "Thumbs.db", "desktop.ini")
_BAD_NAME = re.compile(r"[\x00-\x1f\x7f\\:*?\"<>|]")
_FRONT_MATTER = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)


class PackageError(ValidationError):
    """A package that cannot be read at all (as opposed to item-level problems)."""


@dataclass
class Package:
    """A read package: named members (bytes) plus where it came from."""

    name: str
    format: str  # "markdown" | "json" | "yaml" | "csv" | "zip"
    files: dict[str, bytes] = field(default_factory=dict)
    root: str = ""  # common folder prefix inside a ZIP ("" when none)

    def has(self, path: str) -> bool:
        return self.resolve(path) in self.files

    def resolve(self, path: str, base: str = "") -> str:
        """Normalise a path written in a document. With ``base`` (the document's own path) it
        is relative to the document's folder, so ``../media/a.jpg`` works from
        ``articles/one.md``; the result must still be inside the package."""
        if not base:
            return check_relative_path(path)
        if not isinstance(path, str) or not path.strip():
            raise ValidationError("A file path is missing.")
        raw = unicodedata.normalize("NFC", path.strip())
        if _BAD_NAME.search(raw) or raw.startswith(("/", "~")) or len(raw) > 300:
            raise ValidationError(f'"{path}" is not a safe relative path.')
        joined = posixpath.normpath(posixpath.join(posixpath.dirname(base), raw))
        if joined == ".." or joined.startswith("../"):
            raise ValidationError(f'"{path}" points outside the package.')
        return check_relative_path(joined)

    def read(self, path: str, base: str = "", *, limit: int | None = None) -> bytes:
        key = self.resolve(path, base)
        if key not in self.files:
            raise ValidationError(f'"{path}" is not in the package.')
        data = self.files[key]
        if limit is not None and len(data) > limit:
            raise ValidationError(f'"{path}" is larger than {limit // (1024 * 1024)} MB.')
        return data

    def text(self, path: str, base: str = "") -> str:
        return decode_text(self.read(path, base, limit=MAX_TEXT_BYTES), path)


def check_relative_path(path: Any) -> str:
    """A safe, normalised package-relative path, or ValidationError."""
    if not isinstance(path, str) or not path.strip():
        raise ValidationError("A file path is missing.")
    raw = unicodedata.normalize("NFC", path.strip())
    if len(raw) > 300:
        raise ValidationError("A file path is too long.")
    if _BAD_NAME.search(raw) or raw.startswith("/") or raw.startswith("~"):
        raise ValidationError(f'"{path}" is not a safe relative path.')
    parts = raw.split("/")
    if any(part in ("..", "") for part in parts[:-1]) or parts[-1] in ("", "..", "."):
        raise ValidationError(f'"{path}" is not a safe relative path.')
    clean = posixpath.normpath(raw)
    if clean.startswith("../") or clean == ".." or clean.startswith("/"):
        raise ValidationError(f'"{path}" is not a safe relative path.')
    return clean


def decode_text(data: bytes, label: str = "The file") -> str:
    if len(data) > MAX_TEXT_BYTES:
        raise ValidationError(f"{label} is larger than 1 MB of text.")
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValidationError(f"{label} is not UTF-8 text.") from exc
    if "\x00" in text:
        raise ValidationError(f"{label} contains binary data.")
    return text.replace("\r\n", "\n").replace("\r", "\n")


# ---- YAML -------------------------------------------------------------------------------


class _NoAliasSafeLoader(yaml.SafeLoader):
    """yaml.SafeLoader that refuses anchors and aliases (no expansion attacks)."""

    def compose_node(self, parent, index):  # noqa: D401 - PyYAML hook
        if self.check_event(yaml.events.AliasEvent):
            event = self.peek_event()
            raise yaml.composer.ComposerError(
                None, None, "anchors and aliases (&name / *name) are not allowed", event.start_mark
            )
        event = self.peek_event()
        if getattr(event, "anchor", None):
            raise yaml.composer.ComposerError(
                None, None, "anchors and aliases (&name / *name) are not allowed", event.start_mark
            )
        return super().compose_node(parent, index)


def _depth(value: Any, level: int = 0) -> int:
    if level > MAX_DEPTH:
        return level
    if isinstance(value, dict):
        return max([_depth(v, level + 1) for v in value.values()] or [level])
    if isinstance(value, list):
        return max([_depth(v, level + 1) for v in value] or [level])
    return level


def _plain(value: Any) -> Any:
    """YAML may produce dates and other scalars: normalise to JSON-compatible values."""
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def load_yaml(text: str, label: str = "YAML") -> dict[str, Any]:
    if len(text.encode("utf-8")) > MAX_YAML_BYTES:
        raise ValidationError(f"{label} is too large (limit 128 KB).")
    try:
        value = yaml.load(text, Loader=_NoAliasSafeLoader)  # noqa: S506 - safe subclass
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" (line {mark.line + 1})" if mark is not None else ""
        problem = getattr(exc, "problem", None) or "it could not be read"
        raise ValidationError(f"{label} is not valid YAML{where}: {problem}.") from exc
    if value is None:
        value = {}
    if not isinstance(value, dict):
        raise ValidationError(f"{label} must be a set of `key: value` fields.")
    if _depth(value) > MAX_DEPTH:
        raise ValidationError(f"{label} is nested too deeply.")
    return _plain(value)


def load_json(text: str, label: str = "JSON") -> Any:
    try:
        value = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise ValidationError(f"{label} is not valid JSON: {exc}.") from exc
    if _depth(value) > MAX_DEPTH:
        raise ValidationError(f"{label} is nested too deeply.")
    return value


def split_front_matter(text: str) -> tuple[dict[str, Any], str]:
    """(front matter mapping, Markdown body). No front matter gives ({}, text)."""
    match = _FRONT_MATTER.match(text)
    if not match:
        return {}, text
    return load_yaml(match.group(1), "The front matter"), text[match.end() :]


# ---- ZIP --------------------------------------------------------------------------------


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    return stat.S_ISLNK(info.external_attr >> 16)


def read_zip(data: bytes, name: str) -> Package:
    if len(data) > MAX_PACKAGE_BYTES:
        raise PackageError("The package is larger than 25 MB.")
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, ValueError, OSError) as exc:
        raise PackageError("The file is not a valid ZIP package.") from exc
    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_ENTRIES:
            raise PackageError(f"The package has more than {MAX_ENTRIES} entries.")
        total = 0
        seen: set[str] = set()
        files: dict[str, bytes] = {}
        for info in infos:
            raw_name = info.filename
            if raw_name.startswith(IGNORED_PREFIXES) or raw_name.endswith("/"):
                continue
            if posixpath.basename(raw_name) in IGNORED_NAMES:
                continue
            if info.flag_bits & 0x1:
                raise PackageError("Encrypted ZIP packages are not supported.")
            if _is_symlink(info):
                raise PackageError(f'"{raw_name}" is a link; packages may only contain files.')
            try:
                path = check_relative_path(raw_name)
            except ValidationError as exc:
                raise PackageError(f"Unsafe file name in the package: {exc.message}") from exc
            folded = path.casefold()
            if folded in seen:
                raise PackageError(f'"{path}" appears more than once in the package.')
            seen.add(folded)
            if info.file_size > MAX_FILE_BYTES:
                raise PackageError(f'"{path}" is too large.')
            ratio = info.file_size / info.compress_size if info.compress_size else 0
            if ratio > MAX_RATIO and info.file_size > 1024 * 1024:
                raise PackageError(f'"{path}" is compressed suspiciously well (archive bomb?).')
            total += info.file_size
            if total > MAX_UNCOMPRESSED_BYTES:
                raise PackageError("The package expands to more than 250 MB.")
            # Read with a hard cap: the header's declared size can lie.
            with archive.open(info) as handle:
                content = handle.read(info.file_size + 1)
            if len(content) > info.file_size:
                raise PackageError(f'"{path}" is larger than its ZIP header says.')
            files[path] = content
    if not files:
        raise PackageError("The package is empty.")
    # Packages zipped from a folder have one top-level directory: strip it.
    tops = {p.split("/", 1)[0] for p in files}
    root = ""
    if len(tops) == 1 and all("/" in p for p in files):
        root = tops.pop() + "/"
        files = {p[len(root) :]: v for p, v in files.items()}
    return Package(name=name, format="zip", files=files, root=root)


def read_upload(data: bytes, filename: str, *, text: str | None = None) -> Package:
    """Read pasted text or an uploaded file into a Package."""
    name = posixpath.basename((filename or "").replace("\\", "/"))[:200] or "pasted.md"
    if text is not None:
        body = text.replace("\r\n", "\n").replace("\r", "\n")
        if len(body.encode("utf-8")) > MAX_TEXT_BYTES:
            raise PackageError("Pasted text is larger than 1 MB.")
        fmt = "json" if body.lstrip().startswith(("{", "[")) else "markdown"
        return Package(name=name, format=fmt, files={name: body.encode("utf-8")})
    if not data:
        raise PackageError("The file is empty.")
    if len(data) > MAX_PACKAGE_BYTES:
        raise PackageError("The file is larger than 25 MB.")
    lower = name.lower()
    if data[:4] == b"PK\x03\x04" or lower.endswith(".zip"):
        return read_zip(data, name)
    for suffix, fmt in (
        (".md", "markdown"),
        (".markdown", "markdown"),
        (".txt", "markdown"),
        (".json", "json"),
        (".yaml", "yaml"),
        (".yml", "yaml"),
        (".csv", "csv"),
    ):
        if lower.endswith(suffix):
            decode_text(data, name)  # UTF-8 and size check now, not at commit
            return Package(name=name, format=fmt, files={name: data})
    raise PackageError("Upload a .md, .json, .yaml, .csv or .zip file.")


# ---- small field helpers shared by importers ------------------------------------------


def as_list(value: Any) -> list[Any]:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        return [v.strip() for v in value.split(",") if v.strip()]
    return [value]


def as_text(value: Any, max_len: int | None = None) -> str:
    if value is None:
        return ""
    if isinstance(value, bool | int | float):
        value = str(value)
    if not isinstance(value, str):
        raise ValidationError("Expected text.")
    value = value.strip()
    if max_len is not None and len(value) > max_len:
        raise ValidationError(f"Must be at most {max_len} characters (found {len(value)}).")
    return value
