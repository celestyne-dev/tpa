"""Validation of private digital product files (PDF, EPUB, DOCX, XLSX and ZIP packs).

The decision is based on the actual content, not on the uploaded name or the
browser's declared type: the content is sniffed, the extension must agree with
it, and each format gets structural checks. ZIP-based formats are inspected
entry by entry with hard limits on entry count, total uncompressed size and
compression ratio (decompression bombs), and with path traversal, symlink,
encryption and executable checks. PDFs are parsed (``pypdf``) and every object
is inspected: scripts, launch and other unsafe actions, attachments, rich media
and encryption are refused, while fonts, images and other ordinary content are
not misread as active content (see ``pdf_safety``). Word and Excel files (Office
Open XML) must have their required parts and may not contain macros, ActiveX
controls or embedded objects. Which
formats are accepted is configurable (``RESOURCE_FILE_FORMATS``). A malware
scanner can additionally be configured (see
``PRODUCT_FILES_SCAN_COMMAND``); it runs in the background worker, never in a
web request.
"""

from __future__ import annotations

import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from .pdf_safety import PdfUnreadable, PdfUnsafe, inspect_pdf


@dataclass(frozen=True)
class FileFormat:
    key: str
    label: str
    extensions: tuple[str, ...]
    mime_type: str


FORMATS: dict[str, FileFormat] = {
    f.key: f
    for f in (
        FileFormat("pdf", "PDF", (".pdf",), "application/pdf"),
        FileFormat("epub", "EPUB", (".epub",), "application/epub+zip"),
        FileFormat(
            "docx",
            "Word document (DOCX)",
            (".docx",),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ),
        FileFormat(
            "xlsx",
            "Excel workbook (XLSX)",
            (".xlsx",),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ),
        FileFormat("zip", "ZIP resource pack", (".zip",), "application/zip"),
        # Audio lessons (Publishing Studio): delivered through the same secure downloads.
        FileFormat("mp3", "MP3 audio", (".mp3",), "audio/mpeg"),
        FileFormat("m4a", "M4A audio (AAC)", (".m4a",), "audio/mp4"),
    )
}

# Required part for each Office Open XML format (besides [Content_Types].xml).
_OOXML_MAIN_PART = {"docx": "word/document.xml", "xlsx": "xl/workbook.xml"}
# Parts that carry code or opaque objects. Macro-enabled files (.docm/.xlsm) are refused
# even when renamed, as are ActiveX controls and embedded OLE objects.
_OOXML_FORBIDDEN = re.compile(
    r"(^|/)(vbaProject\.bin|vbaData\.xml)$|(^|/)activeX/|(^|/)embeddings/"
)

# What a resource pack may contain. Executables, scripts, nested archives and SVG
# (which can carry script) are never accepted.
ZIP_ENTRY_EXTENSIONS = frozenset(
    {
        ".pdf",
        ".epub",
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".gif",
        ".txt",
        ".md",
        ".csv",
        ".rtf",
        ".docx",
        ".xlsx",
        ".pptx",
        ".odt",
        ".ods",
        ".odp",
        ".mp3",
        ".m4a",
        ".wav",
        ".mp4",
    }
)
_EXECUTABLE_MAGIC = (b"MZ", b"\x7fELF", b"#!", b"\xca\xfe\xba\xbe", b"\xcf\xfa\xed\xfe")


class FileRejected(ValueError):
    """The file is not acceptable; the message is safe to show to the uploader."""


@dataclass
class FileReport:
    format: FileFormat
    details: dict[str, Any] = field(default_factory=dict)


def safe_display_name(name: str | None, fallback: str = "file") -> str:
    """A display-only version of the uploaded file name (never used as a path)."""
    name = unicodedata.normalize("NFKC", name or "").replace("\\", "/").split("/")[-1]
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip().strip(".")
    name = re.sub(r"[^\w.\- ()]+", "-", name, flags=re.UNICODE)
    return (name or fallback)[:200]


def _sniff(head: bytes) -> str | None:
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"PK\x03\x04"):
        # EPUB stores an uncompressed "mimetype" entry first.
        if head[30:38] == b"mimetype" and b"application/epub+zip" in head[:100]:
            return "epub"
        return "zip"
    if head.startswith(b"ID3") or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0):
        return "mp3"
    if head[4:8] == b"ftyp" and head[8:12] in _M4A_BRANDS:
        return "m4a"
    return None


_M4A_BRANDS = (b"M4A ", b"M4B ", b"mp42", b"isom", b"iso2", b"dash")


def _check_audio(path: Path, kind: str) -> dict[str, Any]:
    """Audio is not executable or a container of other files; check the framing only."""
    with path.open("rb") as handle:
        head = handle.read(4096)
    if kind == "mp3":
        if head.startswith(b"ID3"):
            if len(head) < 10:
                raise FileRejected("The MP3 file is damaged.")
            size = (head[6] << 21) | (head[7] << 14) | (head[8] << 7) | head[9]
            with path.open("rb") as handle:
                handle.seek(10 + size)
                frame = handle.read(2)
            if len(frame) < 2 or frame[0] != 0xFF or frame[1] & 0xE0 != 0xE0:
                raise FileRejected("The MP3 file has no audio after its tags.")
        return {"audio": "mp3"}
    if b"moov" not in head and b"mdat" not in head:
        with path.open("rb") as handle:
            if b"moov" not in handle.read(8 * 1024 * 1024):
                raise FileRejected("The M4A file is damaged (no audio index).")
    return {"audio": "m4a"}


def _check_pdf(path: Path, limits: dict[str, int]) -> dict[str, Any]:
    size = path.stat().st_size
    with path.open("rb") as handle:
        head = handle.read(16)
        if not re.match(rb"%PDF-[12]\.\d", head):
            raise FileRejected("This is not a valid PDF file.")
        handle.seek(max(0, size - 2048))
        tail = handle.read()
    if b"%%EOF" not in tail:
        raise FileRejected("The PDF appears to be truncated or damaged (no end-of-file marker).")
    # Structural inspection of every object (not a byte search, which misread fonts and
    # images as scripts). Anything that can't be inspected completely is refused.
    try:
        inspect_pdf(path)
    except PdfUnsafe as exc:
        raise FileRejected(
            f"PDFs with active or embedded content ({exc.label}) are not accepted. Export or "
            "print the PDF again without scripts, actions, attachments or media."
        ) from exc
    except PdfUnreadable as exc:
        if exc.encrypted:
            raise FileRejected(
                "Password-protected or encrypted PDFs are not accepted. Save an unprotected "
                "copy and upload that."
            ) from exc
        raise FileRejected(
            "This PDF couldn't be checked safely (it may be damaged or unusually built). "
            "Export or print it to PDF again and upload the new file."
        ) from exc
    return {"pdf_version": head[5:8].decode("ascii", "replace")}


def _check_zip(
    path: Path, limits: dict[str, int], *, epub: bool, ooxml: str | None = None
) -> dict[str, Any]:
    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError):
        raise FileRejected("The archive is damaged or not a valid ZIP file.") from None
    with archive:
        infos = archive.infolist()
        if not infos:
            raise FileRejected("The archive is empty.")
        if len(infos) > limits["max_entries"]:
            raise FileRejected(f"The archive has more than {limits['max_entries']} entries.")
        declared = sum(i.file_size for i in infos)
        compressed = sum(i.compress_size for i in infos) or 1
        if declared > limits["max_uncompressed"]:
            raise FileRejected("The archive expands to more than the allowed size.")
        if declared / compressed > limits["max_ratio"]:
            raise FileRejected("The archive's compression ratio is suspiciously high.")
        files = 0
        for info in infos:
            name = info.filename
            parts = PurePosixPath(name.replace("\\", "/")).parts
            if (
                not name
                or "\x00" in name
                or name.startswith(("/", "\\"))
                or re.match(r"^[A-Za-z]:", name)
                or ".." in parts
            ):
                raise FileRejected("The archive contains unsafe file paths.")
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise FileRejected("The archive contains symbolic links, which are not allowed.")
            if info.flag_bits & 0x1:
                raise FileRejected("Encrypted archives are not accepted.")
            if info.is_dir():
                continue
            files += 1
            if ooxml:
                if _OOXML_FORBIDDEN.search(name):
                    raise FileRejected(
                        "Documents with macros, ActiveX controls or embedded objects are not "
                        "accepted. Save a plain .docx/.xlsx copy and upload that."
                    )
                continue
            if epub:
                continue
            if parts and (parts[0] == "__MACOSX" or parts[-1] == ".DS_Store"):
                continue
            suffix = PurePosixPath(name).suffix.lower()
            if suffix not in ZIP_ENTRY_EXTENSIONS:
                raise FileRejected(
                    f"“{safe_display_name(name)}” is not an allowed file type inside a resource "
                    "pack (executables, scripts and nested archives are refused)."
                )
        # Read every entry with a hard cap: headers can lie about sizes, and this also
        # verifies each entry's CRC (file integrity).
        total = 0
        for info in infos:
            if info.is_dir():
                continue
            seen = 0
            try:
                with archive.open(info) as member:
                    first = member.read(8)
                    if not epub and first.startswith(_EXECUTABLE_MAGIC):
                        raise FileRejected("The archive contains an executable file.")
                    seen += len(first)
                    while chunk := member.read(1024 * 1024):
                        seen += len(chunk)
                        if seen > info.file_size or total + seen > limits["max_uncompressed"]:
                            raise FileRejected("The archive expands beyond its declared size.")
            except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError, EOFError):
                raise FileRejected("The archive is damaged (an entry failed its check).") from None
            except RuntimeError:  # encrypted entry
                raise FileRejected("Encrypted archives are not accepted.") from None
            total += seen
        if ooxml:
            names = {i.filename for i in infos}
            if "[Content_Types].xml" not in names or _OOXML_MAIN_PART[ooxml] not in names:
                raise FileRejected(
                    f"This {FORMATS[ooxml].label} is missing its required structure."
                )
            types = archive.read("[Content_Types].xml").lower()
            if b"macroenabled" in types or b"vbaproject" in types:
                raise FileRejected(
                    "Macro-enabled documents are not accepted. Save a plain .docx/.xlsx copy."
                )
        if epub:
            names = {i.filename for i in infos}
            if infos[0].filename != "mimetype" or "META-INF/container.xml" not in names:
                raise FileRejected("This EPUB is missing its required structure.")
            if archive.read("mimetype").strip() != b"application/epub+zip":
                raise FileRejected("This EPUB has an invalid mimetype entry.")
        return {"entries": files, "uncompressed_bytes": total}


def validate_file(path: Path, original_name: str, limits: dict[str, int]) -> FileReport:
    """Validate a received file. Raises FileRejected with a user-facing message."""
    with path.open("rb") as handle:
        head = handle.read(120)
    if not head:
        raise FileRejected("The file is empty.")
    if head.startswith(_EXECUTABLE_MAGIC):
        raise FileRejected("Executable files are not accepted.")
    kind = _sniff(head)
    suffix = Path(safe_display_name(original_name)).suffix.lower()
    if kind == "zip" and suffix in (".docx", ".xlsx"):
        # Office documents are ZIP containers; the name says which, the structure check
        # below confirms it.
        kind = suffix[1:]
    allowed_formats = limits.get("formats", FORMATS)
    if kind is None or kind not in allowed_formats:
        allowed = ", ".join(FORMATS[k].label for k in allowed_formats if k in FORMATS)
        raise FileRejected(f"Unsupported file type. Allowed: {allowed}.")
    fmt = FORMATS[kind]
    if suffix not in fmt.extensions:
        raise FileRejected(
            f"The file content is {fmt.label}, but its name ends in “{suffix or 'nothing'}”. "
            f"Rename it to end in {fmt.extensions[0]}."
        )
    if kind == "pdf":
        details = _check_pdf(path, limits)
    elif kind in ("mp3", "m4a"):
        details = _check_audio(path, kind)
    elif kind in _OOXML_MAIN_PART:
        details = _check_zip(path, limits, epub=False, ooxml=kind)
    else:
        details = _check_zip(path, limits, epub=kind == "epub")
    return FileReport(fmt, details)
