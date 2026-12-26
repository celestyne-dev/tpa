"""The shared import workflow: preview -> (edit overrides) -> commit, cancel or undo.

Every content type plugs in an ``Importer`` (see ``articles.py``, ``programmes.py``,
``products.py``). The engine owns what they have in common:

- reading and limiting the package (``package.py``);
- staging the raw package privately so the commit re-reads exactly what was previewed;
- duplicate-package detection (same checksum already committed and not undone);
- one database transaction per commit: any failure rolls back every record, and files
  written to storage during the commit are removed (no orphans);
- guarded undo: only records unchanged since the import (and never published) are removed;
- audit logging of every step.

Imports never publish: importers create drafts only, and nothing here requests a site build.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass, field
from datetime import UTC, timedelta
from typing import Any, Protocol

from flask import current_app
from sqlalchemy import select

from ...auth.rbac import effective_permissions
from ...extensions import db
from ...models import ContentImport, User
from ...models.types import utcnow as UTC_NOW
from ...storage import get_storage
from ...utils.errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from ...utils.validation import SLUG_RE
from .. import audit_service
from ..admin.media_admin import Written, remove_files
from .package import Package, PackageError, read_upload

PREVIEW_TTL = timedelta(hours=24)
MAX_PREVIEW_ITEMS = 200
MAX_PROBLEM_ITEMS = 2000


@dataclass
class Item:
    """One record an import would create (article, programme, product, quote...)."""

    index: int
    type: str
    title: str = ""
    slug: str = ""
    source: str = ""  # file inside the package
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)  # shown in the preview
    data: dict[str, Any] = field(default_factory=dict)  # importer-private, not stored

    def public(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "type": self.type,
            "title": self.title,
            "slug": self.slug,
            "source": self.source,
            "errors": self.errors,
            "warnings": self.warnings,
            "summary": self.summary,
        }


@dataclass
class Parsed:
    items: list[Item] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)  # package-level
    warnings: list[str] = field(default_factory=list)


class Importer(Protocol):
    kind: str
    label: str
    required_permissions: tuple[str, ...]

    def parse(self, package: Package, actor: User) -> Parsed: ...

    def check_slug(self, slug: str) -> str | None:
        """A problem with using ``slug`` for a new record, or None."""

    def commit(
        self, package: Package, parsed: Parsed, actor: User, written: Written
    ) -> list[dict[str, Any]]: ...

    def undo_problem(self, record: dict[str, Any]) -> str | None: ...

    def undo(self, record: dict[str, Any], actor: User) -> list[tuple[str, bool]]: ...


_REGISTRY: dict[str, Importer] = {}


def register(importer: Importer) -> Importer:
    _REGISTRY[importer.kind] = importer
    return importer


def importers() -> dict[str, Importer]:
    if not _REGISTRY:  # import side effects register the built-in importers
        from . import (  # noqa: F401
            articles,
            learning_paths,
            newsletters,
            pages,
            products,
            programmes,
            quote_library,
            quotes,
        )
    return _REGISTRY


def get_importer(kind: str) -> Importer:
    importer = importers().get(kind)
    if importer is None:
        raise ValidationError("Unknown import type.", details={"kind": ["Unknown import type."]})
    return importer


def can_use(importer: Importer, actor: User) -> bool:
    granted = effective_permissions(actor)
    return all(str(p) in granted for p in importer.required_permissions)


def _require(importer: Importer, actor: User) -> None:
    if not can_use(importer, actor):
        raise ForbiddenError(f"You don't have permission to import {importer.label.lower()}.")


def available_kinds(actor: User) -> list[dict[str, Any]]:
    return [
        {"kind": imp.kind, "label": imp.label, "templates": getattr(imp, "templates", [])}
        for imp in importers().values()
        if can_use(imp, actor)
    ]


# ---- staging ----------------------------------------------------------------------------


def _stage_key(token: str) -> str:
    return f"imports/{token}/package.bin"


def _read_staged(job: ContentImport, text_mode: bool) -> Package:
    if not job.staged_key:
        raise ConflictError("This import's package is no longer available. Upload it again.")
    try:
        data = get_storage().read(job.staged_key, public=False)
    except (FileNotFoundError, OSError) as exc:
        raise ConflictError(
            "This import's package is no longer available. Upload it again."
        ) from exc
    if hashlib.sha256(data).hexdigest() != job.checksum:
        raise ConflictError("The staged package changed after the preview. Upload it again.")
    if text_mode:
        return read_upload(b"", job.source_name, text=data.decode("utf-8"))
    return read_upload(data, job.source_name)


def _drop_staged(job: ContentImport) -> None:
    if job.staged_key:
        try:
            get_storage().delete(job.staged_key, public=False)
        except Exception:  # pragma: no cover - best effort; prune_expired retries
            current_app.logger.warning("Could not remove staged import %s", job.id)
        job.staged_key = None


# ---- workflow ---------------------------------------------------------------------------


def _apply_overrides(importer: Importer, parsed: Parsed, overrides: dict[str, Any]) -> None:
    """Editor choices from the preview: a different slug, or skip an item."""
    by_index = {item.index: item for item in parsed.items}
    for change in overrides.get("items") or []:
        item = by_index.get(change.get("index"))
        if item is None:
            continue
        if change.get("skip"):
            item.data["skip"] = True
            continue
        slug = change.get("slug")
        if slug is not None and slug != item.slug:
            slug = str(slug).strip()
            item.errors = [e for e in item.errors if not e.startswith("Slug")]
            if not SLUG_RE.match(slug) or len(slug) > 200:
                item.errors.append("Slug: use lowercase letters, numbers and hyphens.")
            elif problem := importer.check_slug(slug):
                item.errors.append(f"Slug: {problem}")
            item.slug = slug
            item.data["slug"] = slug
    slugs: dict[str, int] = {}
    for item in parsed.items:
        if item.data.get("skip") or not item.slug:
            continue
        if item.slug in slugs:
            item.errors.append(f'Slug: "{item.slug}" is used by another item in this package.')
        slugs[item.slug] = item.index


def _summary(parsed: Parsed, duplicate_of: int | None) -> dict[str, Any]:
    # The first MAX_PREVIEW_ITEMS items, plus every later item that has an error or a
    # warning (so nothing that needs attention is hidden in a large file).
    shown = parsed.items[:MAX_PREVIEW_ITEMS]
    shown += [i for i in parsed.items[MAX_PREVIEW_ITEMS:] if i.errors or i.warnings][
        :MAX_PROBLEM_ITEMS
    ]
    items = [item.public() for item in shown]
    return {
        "items": items,
        "hidden": len(parsed.items) - len(items),
        "errors": parsed.errors,
        "warnings": parsed.warnings,
        "duplicate_of": duplicate_of,
        "counts": {
            "items": len(parsed.items),
            "ready": sum(1 for i in parsed.items if not i.errors),
            "with_errors": sum(1 for i in parsed.items if i.errors),
            "warnings": sum(len(i.warnings) for i in parsed.items) + len(parsed.warnings),
        },
    }


def _duplicate_of(kind: str, checksum: str) -> int | None:
    return db.session.scalar(
        select(ContentImport.id)
        .where(
            ContentImport.kind == kind,
            ContentImport.checksum == checksum,
            ContentImport.status == "committed",
        )
        .order_by(ContentImport.id.desc())
        .limit(1)
    )


def preview(
    kind: str, actor: User, *, data: bytes = b"", filename: str = "", text: str | None = None
) -> ContentImport:
    importer = get_importer(kind)
    _require(importer, actor)
    package = read_upload(data, filename, text=text)
    raw = text.encode("utf-8") if text is not None else data
    checksum = hashlib.sha256(raw).hexdigest()
    parsed = importer.parse(package, actor)
    _apply_overrides(importer, parsed, {})
    if not parsed.items and not parsed.errors:
        parsed.errors.append("Nothing to import was found in the package.")
    duplicate = _duplicate_of(kind, checksum)
    if duplicate:
        parsed.warnings.insert(
            0,
            f"This exact package was already imported (import #{duplicate}). Importing it "
            "again creates duplicates; confirm only if that is what you want.",
        )
    token = secrets.token_hex(12)
    job = ContentImport(
        kind=kind,
        status="previewed",
        source_name=package.name,
        source_format="text" if text is not None else package.format,
        checksum=checksum,
        size_bytes=len(raw),
        staged_key=_stage_key(token),
        preview=_summary(parsed, duplicate),
        records=[],
        error="",
        created_by_id=actor.id,
    )
    get_storage().save(job.staged_key, raw, public=False)
    db.session.add(job)
    try:
        db.session.flush()
        audit_service.record(
            "import.previewed",
            "content_import",
            job.id,
            actor=actor,
            details={"kind": kind, "file": package.name, **job.preview["counts"]},
        )
    except Exception:
        get_storage().delete(job.staged_key, public=False)
        raise
    return job


def get_job(job_id: int, actor: User) -> ContentImport:
    job = db.session.get(ContentImport, job_id)
    if job is None:
        raise NotFoundError("Import not found.")
    importer = get_importer(job.kind)
    if job.created_by_id != actor.id and not can_use(importer, actor):
        raise NotFoundError("Import not found.")
    return job


def _expired(job: ContentImport) -> bool:
    created = job.created_at
    if created.tzinfo is None:
        created = created.replace(tzinfo=UTC)
    return UTC_NOW() - created > PREVIEW_TTL


def commit(job_id: int, actor: User, overrides: dict[str, Any] | None = None) -> ContentImport:
    overrides = overrides or {}
    job = get_job(job_id, actor)
    importer = get_importer(job.kind)
    _require(importer, actor)
    if job.created_by_id != actor.id:
        raise ForbiddenError("Only the person who uploaded this package can confirm it.")
    if job.status != "previewed":
        raise ConflictError(f"This import is already {job.status}.")
    if _expired(job):
        raise ConflictError("This preview has expired. Upload the package again.")
    package = _read_staged(job, job.source_format == "text")
    parsed = importer.parse(package, actor)
    _apply_overrides(importer, parsed, overrides)
    if parsed.errors:
        raise ValidationError(
            "The package has problems that must be fixed first.", details={"package": parsed.errors}
        )
    chosen = [i for i in parsed.items if not i.data.get("skip")]
    if not chosen:
        raise ValidationError("Choose at least one item to import.")
    blocking = {str(i.index): i.errors for i in chosen if i.errors}
    if blocking:
        job.preview = _summary(parsed, job.preview.get("duplicate_of"))
        db.session.commit()
        raise ValidationError(
            "Some items have problems. Fix them, change their slug, or skip them.",
            details={"items": blocking},
        )
    if _duplicate_of(job.kind, job.checksum) and not overrides.get("allow_duplicate"):
        raise ConflictError(
            "This exact package was already imported. Confirm again to import a duplicate.",
            details={"allow_duplicate": ["Required to import the same package twice."]},
        )
    parsed.items = chosen
    written = Written()
    try:
        records = importer.commit(package, parsed, actor, written)
        db.session.flush()
    except Exception as exc:
        db.session.rollback()
        written.cleanup()
        _record_failure(job_id, actor, exc)
        raise
    job.records = records
    job.status = "committed"
    job.committed_at = UTC_NOW()
    job.finished_at = job.committed_at
    _drop_staged(job)
    audit_service.record(
        "import.committed",
        "content_import",
        job.id,
        actor=actor,
        details={
            "kind": job.kind,
            "file": job.source_name,
            "created": [{k: r.get(k) for k in ("type", "id", "slug")} for r in records][:50],
            "drafts_only": True,
        },
    )
    db.session.commit()
    return job


def _record_failure(job_id: int, actor: User, exc: BaseException) -> None:
    """After a rolled-back commit, note the failure (the preview stays usable)."""
    message = exc.message if hasattr(exc, "message") else type(exc).__name__
    try:
        job = db.session.get(ContentImport, job_id)
        if job is not None:
            job.error = str(message)[:500]
        audit_service.record(
            "import.failed",
            "content_import",
            job_id,
            actor=actor,
            details={"reason": str(message)[:200]},
        )
        db.session.commit()
    except Exception:  # pragma: no cover - never mask the original error
        db.session.rollback()


def cancel(job_id: int, actor: User) -> ContentImport:
    job = get_job(job_id, actor)
    if job.status != "previewed":
        raise ConflictError(f"This import is already {job.status}.")
    job.status = "cancelled"
    job.finished_at = UTC_NOW()
    _drop_staged(job)
    audit_service.record("import.cancelled", "content_import", job.id, actor=actor)
    db.session.commit()
    return job


def undo_check(job: ContentImport) -> list[dict[str, Any]]:
    importer = get_importer(job.kind)
    problems = []
    for record in job.records:
        problem = importer.undo_problem(record)
        if problem:
            problems.append(
                {**{k: record.get(k) for k in ("type", "id", "slug")}, "problem": problem}
            )
    return problems


def undo(job_id: int, actor: User) -> ContentImport:
    job = get_job(job_id, actor)
    importer = get_importer(job.kind)
    _require(importer, actor)
    if job.status != "committed":
        raise ConflictError("Only a completed import can be undone.")
    other = getattr(importer, "undo_any_permission", None)
    if job.created_by_id != actor.id and not (other and other in effective_permissions(actor)):
        raise ForbiddenError("Only the person who ran this import can undo it.")
    problems = undo_check(job)
    if problems:
        raise ConflictError(
            "Some imported records have changed since the import, so nothing was undone.",
            details={"records": problems},
        )
    keys: list[tuple[str, bool]] = []
    try:
        for record in reversed(job.records):
            keys += importer.undo(record, actor)
        job.status = "undone"
        job.undone_by_id = actor.id
        job.finished_at = UTC_NOW()
        audit_service.record(
            "import.undone",
            "content_import",
            job.id,
            actor=actor,
            details={"removed": len(job.records)},
        )
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    # Storage removals run after the commit: (key, public) for media, callables for others.
    remove_files([k for k in keys if not callable(k)])
    for remove in (k for k in keys if callable(k)):
        try:
            remove()
        except Exception:  # pragma: no cover - best effort, the records are already gone
            current_app.logger.warning("Could not remove a file after undoing import %s", job.id)
    return job


def job_dict(job: ContentImport, actor: User | None = None) -> dict[str, Any]:
    data = {
        "id": job.id,
        "kind": job.kind,
        "status": job.status,
        "source_name": job.source_name,
        "source_format": job.source_format,
        "size_bytes": job.size_bytes,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "committed_at": job.committed_at.isoformat() if job.committed_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "created_by": job.created_by.display_name if job.created_by else None,
        "preview": job.preview,
        "records": job.records,
        "error": job.error,
        "expired": job.status == "previewed" and _expired(job),
    }
    if job.status == "committed":
        data["undo_problems"] = undo_check(job)
    return data


def list_jobs(actor: User, *, page: int = 1, page_size: int = 25) -> dict[str, Any]:
    kinds = [k for k, imp in importers().items() if can_use(imp, actor)]
    stmt = select(ContentImport).where(
        (ContentImport.created_by_id == actor.id) | ContentImport.kind.in_(kinds)
    )
    total = db.session.scalar(select(db.func.count()).select_from(stmt.subquery()))
    rows = db.session.scalars(
        stmt.order_by(ContentImport.id.desc()).limit(page_size).offset((page - 1) * page_size)
    ).all()
    items = []
    for job in rows:
        d = job_dict(job)
        d.pop("preview")
        d["counts"] = job.preview.get("counts", {})
        items.append(d)
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def prune_expired(limit: int = 200) -> int:
    """Mark old previews expired and remove their staged packages (bounded batch)."""
    cutoff = UTC_NOW() - PREVIEW_TTL
    jobs = db.session.scalars(
        select(ContentImport)
        .where(ContentImport.status == "previewed", ContentImport.created_at < cutoff)
        .limit(limit)
    ).all()
    for job in jobs:
        job.status = "expired"
        job.finished_at = UTC_NOW()
        _drop_staged(job)
    db.session.commit()
    return len(jobs)


__all__ = [
    "Item",
    "Parsed",
    "PackageError",
    "available_kinds",
    "cancel",
    "commit",
    "get_job",
    "job_dict",
    "list_jobs",
    "preview",
    "prune_expired",
    "register",
    "undo",
]
