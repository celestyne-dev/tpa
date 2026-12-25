"""Image Studio: saved templates, previews and batch generation jobs.

**How jobs run.** A job is a row per (quote, size). Processing happens in short steps of
at most ``STEP_SECONDS`` / ``STEP_ITEMS`` (``POST …/jobs/<id>/run``, called repeatedly by
the Image Studio page while it is open, and by ``flask quotes run-image-jobs``), so no
request is ever long and normal API requests and site publishing are never blocked. Items
are claimed with a conditional update, so two steps never render the same item; a step
that dies leaves its item "pending" and it is retried. Each item renders from the job's
design *snapshot*, so retries produce identical files.

**Storage.** Exact output files (PNG/JPEG/WebP) are kept privately for the job's ZIP
(``quote-images/job-<id>/…``) and deleted after ``QUOTE_IMAGE_JOB_RETENTION_DAYS``. With
"save to Media Library", each image is also added as a new Media Library asset (the
library's own processing; originals are never overwritten) and linked to its quote
(``QuoteImage``), which also keeps it out of the unused-media report. A global quota
(``QUOTE_IMAGE_STORAGE_MB``) and per-job limits apply.
"""

from __future__ import annotations

import contextlib
import io
import re
import time
import zipfile
from datetime import UTC, date, datetime, timedelta
from typing import Any

from flask import current_app
from sqlalchemy import func, select, update

from ....extensions import db
from ....models import (
    MediaAsset,
    Quote,
    QuoteImage,
    QuoteImageJob,
    QuoteImageJobItem,
    QuoteImageTemplate,
    User,
)
from ....storage import get_storage
from ....utils.errors import NotFoundError, ValidationError
from ... import audit_service
from ...serializers import iso
from ..library import attribution_line, require
from . import presets, render

MAX_QUOTES = 200
MAX_SIZES = 5
MAX_ITEMS = 600
MAX_ACTIVE_JOBS = 3
STEP_SECONDS = 4.0
STEP_ITEMS = 6
MAX_ATTEMPTS = 3
STALE = timedelta(minutes=5)


def _now() -> datetime:
    return datetime.now(UTC)


def _cfg(key: str, default: int) -> int:
    return int(current_app.config.get(key, default))


# ---- templates --------------------------------------------------------------------------


def template_dict(t: QuoteImageTemplate) -> dict[str, Any]:
    return {
        "id": t.id,
        "name": t.name,
        "base_preset": t.base_preset,
        "design": t.settings,
        "status": t.status,
        "version": t.version,
        "system": False,
        "updated_at": iso(t.updated_at),
    }


def list_templates(include_archived: bool = False) -> list[dict[str, Any]]:
    builtin = [
        {
            "id": f"preset:{p['key']}",
            "name": p["label"],
            "description": p["description"],
            "base_preset": p["key"],
            "design": p["design"],
            "status": "active",
            "system": True,
        }
        for p in presets.preset_list()
    ]
    stmt = select(QuoteImageTemplate).order_by(QuoteImageTemplate.name)
    if not include_archived:
        stmt = stmt.where(QuoteImageTemplate.status == "active")
    return builtin + [template_dict(t) for t in db.session.scalars(stmt)]


def resolve_design(ref: Any, override: Any = None) -> tuple[str, str, dict[str, Any], list[str]]:
    """(template name, base preset, validated design, warnings) for a template reference
    (``preset:<key>`` or a saved template id) plus optional unsaved changes."""
    if isinstance(ref, str) and ref.startswith("preset:"):
        key = ref[7:]
        if key not in presets.PRESETS:
            raise ValidationError("Unknown preset.")
        name, base, stored = presets.PRESETS[key]["label"], key, {}
    else:
        t = db.session.get(QuoteImageTemplate, ref) if isinstance(ref, int) else None
        if t is None:
            raise NotFoundError("Design template not found.")
        name, base, stored = t.name, t.base_preset, t.settings
    merged: dict[str, Any] = {g: dict(v) for g, v in (stored or {}).items()}
    for group, values in (override or {}).items():
        if isinstance(values, dict):
            merged.setdefault(group, {}).update(values)
        else:
            merged[group] = values
    design, warnings = presets.validate(merged, base_preset=base)
    return name, base, design, warnings


def _diff(design: dict[str, Any], base: str) -> dict[str, Any]:
    """Only the values that differ from the base preset (what a saved template stores)."""
    preset = presets.PRESETS[base]["design"]
    return {
        g: {k: v for k, v in vals.items() if preset[g].get(k) != v}
        for g, vals in design.items()
        if any(preset[g].get(k) != v for k, v in vals.items())
    }


def save_template(
    data: dict[str, Any], actor: User, template: QuoteImageTemplate | None = None
) -> QuoteImageTemplate:
    require(actor, "media", "Saving design templates needs media.upload.")
    name = re.sub(r"\s+", " ", str((data or {}).get("name") or "")).strip()
    if not name or len(name) > 120 or "<" in name:
        raise ValidationError(details={"name": ["Between 1 and 120 characters of plain text."]})
    base = (data or {}).get("base_preset") or (template.base_preset if template else "classic")
    if base not in presets.PRESETS:
        raise ValidationError(details={"base_preset": ["Unknown preset."]})
    design, _w = presets.validate((data or {}).get("design") or {}, base_preset=base)
    if template is None:
        template = QuoteImageTemplate(created_by_id=actor.id)
        db.session.add(template)
    else:
        if data.get("version") not in (None, template.version):
            raise ValidationError("This template changed since you opened it; reload it first.")
        template.version += 1
    template.name, template.base_preset, template.settings = name, base, _diff(design, base)
    db.session.flush()
    audit_service.record(
        "quote_template.saved",
        "quote_image_template",
        template.id,
        actor=actor,
        details={"name": name},
    )
    return template


def get_template(template_id: int) -> QuoteImageTemplate:
    t = db.session.get(QuoteImageTemplate, template_id)
    if t is None:
        raise NotFoundError("Design template not found.")
    return t


def set_template_status(t: QuoteImageTemplate, status: str, actor: User) -> QuoteImageTemplate:
    require(actor, "media", "Managing design templates needs media.upload.")
    if status not in ("active", "archived"):
        raise ValidationError("Unknown status.")
    t.status = status
    audit_service.record(f"quote_template.{status}", "quote_image_template", t.id, actor=actor)
    return t


def export_template(ref: Any) -> dict[str, Any]:
    name, base, design, _w = resolve_design(ref)
    return {
        "schema": "tpa.quote-image-template/1",
        "name": name,
        "base_preset": base,
        "design": _diff(design, base),
    }


def import_template(data: Any, actor: User) -> QuoteImageTemplate:
    if not isinstance(data, dict) or data.get("schema") != "tpa.quote-image-template/1":
        raise ValidationError("Upload a tpa.quote-image-template/1 JSON file.")
    return save_template(
        {
            "name": data.get("name"),
            "base_preset": data.get("base_preset"),
            "design": data.get("design"),
        },
        actor,
    )


# ---- preview ---------------------------------------------------------------------------


def _quote_text(quote: Quote) -> tuple[str, str | None]:
    return quote.text, (
        attribution_line(quote) if quote.author_designation != "tpa" else "Think Positive Always"
    )


def preview(data: dict[str, Any], actor: User) -> tuple[bytes, list[str], dict[str, Any]]:
    """A downscaled PNG of exactly what export would produce (rendered at full size)."""
    require(actor, "view")
    _name, _base, design, warnings = resolve_design(data.get("template"), data.get("design"))
    size_key = data.get("size") or "portrait"
    size = presets.size_of(size_key)
    if data.get("quote_id"):
        quote = (
            db.session.get(Quote, data["quote_id"]) if isinstance(data["quote_id"], int) else None
        )
        if quote is None:
            raise NotFoundError("Quote not found.")
        text, attribution = _quote_text(quote)
    elif data.get("text"):
        text = str(data["text"]).strip()[:1200]
        attribution = (str(data.get("attribution") or "").strip()[:160]) or None
        if not text or "<" in text:
            raise ValidationError("Enter the quote text (plain text).")
    else:
        text, attribution = render.SAMPLES.get(
            data.get("sample") or "medium", render.SAMPLES["medium"]
        )
    try:
        result = render.render(
            design, text, attribution, size, guides=bool(data.get("guides")), day=date.today()
        )
    except render.DoesNotFit as exc:
        return b"", [str(exc)], {"fits": False, "width": size[0], "height": size[1]}
    img = result.image
    img.thumbnail((720, 720))
    buf = io.BytesIO()
    img.save(buf, "PNG", compress_level=3)
    return (
        buf.getvalue(),
        warnings + result.warnings,
        {"fits": True, "width": size[0], "height": size[1], "quote_size": result.quote_size},
    )


# ---- jobs --------------------------------------------------------------------------------


def job_dict(job: QuoteImageJob, with_items: bool = False) -> dict[str, Any]:
    data = {
        "id": job.id,
        "status": job.status,
        "template": job.template_name,
        "options": job.options,
        "total": job.total,
        "done": job.done,
        "failed": job.failed,
        "pending": max(0, job.total - job.done - job.failed),
        "bytes_written": job.bytes_written,
        "error": job.error,
        "created_by": job.created_by.display_name if job.created_by else None,
        "created_at": iso(job.created_at),
        "started_at": iso(job.started_at),
        "finished_at": iso(job.finished_at),
        "zip_available": job.done > 0
        and job.status in ("completed", "partial", "cancelled", "running"),
    }
    if with_items:
        data["items"] = [
            {
                "id": i.id,
                "quote_id": i.quote_id,
                "quote_text": i.quote.text[:120] if i.quote else "(deleted)",
                "size": i.size_key,
                "status": i.status,
                "attempts": i.attempts,
                "error": i.error,
                "warnings": i.warnings,
                "media_asset_id": i.media_asset_id,
                "url": f"/api/v1/admin/quotes-studio/image-jobs/{job.id}/items/{i.id}/file"
                if i.status == "done"
                else None,
            }
            for i in db.session.scalars(
                select(QuoteImageJobItem)
                .where(QuoteImageJobItem.job_id == job.id)
                .order_by(QuoteImageJobItem.id)
            )
        ]
    return data


def list_jobs(limit: int = 30) -> list[dict[str, Any]]:
    return [
        job_dict(j)
        for j in db.session.scalars(
            select(QuoteImageJob).order_by(QuoteImageJob.created_at.desc()).limit(limit)
        )
    ]


def get_job(job_id: int) -> QuoteImageJob:
    job = db.session.get(QuoteImageJob, job_id)
    if job is None:
        raise NotFoundError("Image job not found.")
    return job


def storage_used() -> int:
    return int(
        db.session.scalar(select(func.coalesce(func.sum(QuoteImageJob.bytes_written), 0))) or 0
    )


def create_job(data: dict[str, Any], actor: User) -> QuoteImageJob:
    require(actor, "media", "Generating quote images needs media.upload.")
    prune()
    active = db.session.scalar(
        select(func.count()).where(QuoteImageJob.status.in_(("queued", "running")))
    )
    if active >= MAX_ACTIVE_JOBS:
        raise ValidationError(
            f"At most {MAX_ACTIVE_JOBS} image jobs can run at once; wait for one to finish."
        )
    ids = data.get("quote_ids")
    if (
        not isinstance(ids, list)
        or not 1 <= len(ids) <= MAX_QUOTES
        or not all(isinstance(i, int) for i in ids)
    ):
        raise ValidationError(f"Choose between 1 and {MAX_QUOTES} quotes.")
    sizes = data.get("sizes") or ["portrait"]
    if not isinstance(sizes, list) or not 1 <= len(sizes) <= MAX_SIZES:
        raise ValidationError(f"Choose between 1 and {MAX_SIZES} sizes.")
    for s in sizes:
        presets.size_of(s)
    fmt = data.get("format") or "png"
    if fmt not in presets.FORMATS:
        raise ValidationError("Choose PNG, JPEG or WebP.")
    if len(ids) * len(sizes) > MAX_ITEMS:
        raise ValidationError(f"At most {MAX_ITEMS} images per job.")
    quota = _cfg("QUOTE_IMAGE_STORAGE_MB", 1024) * 1024 * 1024
    if storage_used() >= quota:
        raise ValidationError("The Image Studio storage quota is full: delete old jobs first.")
    quotes = {q.id: q for q in db.session.scalars(select(Quote).where(Quote.id.in_(ids)))}
    missing = [i for i in ids if i not in quotes]
    if missing:
        raise ValidationError(f"Quotes not found: {missing[:10]}.")
    name, base, design, _w = resolve_design(data.get("template"), data.get("design"))
    job = QuoteImageJob(
        status="queued",
        template_name=name,
        design=design,
        options={
            "sizes": sizes,
            "format": fmt,
            "save_to_library": bool(data.get("save_to_library", True)),
            "attach": data.get("attach")
            if data.get("attach") in ("none", "if_empty", "replace")
            else "if_empty",
            "base_preset": base,
        },
        created_by_id=actor.id,
    )
    db.session.add(job)
    db.session.flush()
    for qid in dict.fromkeys(ids):
        for s in sizes:
            db.session.add(QuoteImageJobItem(job_id=job.id, quote_id=qid, size_key=s))
    job.total = len(dict.fromkeys(ids)) * len(sizes)
    audit_service.record(
        "quote_image_job.created",
        "quote_image_job",
        job.id,
        actor=actor,
        details={"items": job.total, "template": name},
    )
    return job


def _key(job: QuoteImageJob, item: QuoteImageJobItem, ext: str) -> str:
    return f"quote-images/job-{job.id}/{item.id}-{item.size_key}.{ext}"


EXT = {"png": "png", "jpeg": "jpg", "webp": "webp"}


def _process_item(job: QuoteImageJob, item: QuoteImageJobItem, actor: User | None) -> None:
    quote = item.quote
    if quote is None:
        item.status, item.error = "skipped", "The quote was deleted."
        return
    # Rendering is always allowed (for review, in this private job). Saving to the Media
    # Library makes a graphic public, so it needs rights that allow downloads or social use
    # and an approved review.
    from ..library import usage_permissions

    allowed = usage_permissions(quote)
    usage_ok = allowed["downloads"] or allowed["social"]
    text, attribution = _quote_text(quote)
    try:
        result = render.render(
            job.design,
            text,
            attribution,
            presets.size_of(item.size_key),
            day=date.today(),
            seed_key=f"{quote.id}",
        )
    except render.DoesNotFit as exc:
        item.status, item.error = "failed", str(exc)[:500]
        return
    fmt = job.options.get("format", "png")
    data, _mime = result.encode(fmt)
    get_storage().save(_key(job, item, EXT[fmt]), data, public=False)
    job.bytes_written += len(data)
    item.warnings = result.warnings[:5]
    if job.options.get("save_to_library") and usage_ok:
        from ...admin.media_admin import Written, upload

        written = Written()
        uploader = actor or (job.created_by if job.created_by else None)
        if uploader is None:
            item.status, item.error = "failed", "The job's creator no longer exists."
            return
        png, _m = result.encode("png")
        try:
            asset, _created = upload(
                png,
                f"quote-{quote.slug[:60]}-{item.size_key}.png",
                {
                    "title": f"Quote graphic: {quote.text[:120]}",
                    "alt_text": "",
                    "category": "quotes",
                    "credit": "Think Positive Always",
                },
                uploader,
                written,
            )
        except ValidationError as exc:
            written.cleanup()
            item.status, item.error = "failed", exc.message[:500]
            return
        item.media_asset_id = asset.id
        w, h = presets.size_of(item.size_key)
        if not db.session.scalar(
            select(QuoteImage.id).where(
                QuoteImage.quote_id == quote.id, QuoteImage.media_asset_id == asset.id
            )
        ):
            db.session.add(
                QuoteImage(
                    quote_id=quote.id,
                    media_asset_id=asset.id,
                    size_key=item.size_key,
                    width=w,
                    height=h,
                    template_name=job.template_name,
                    job_id=job.id,
                )
            )
        attach = job.options.get("attach", "if_empty")
        if attach == "replace" or (attach == "if_empty" and quote.image_id is None):
            quote.image_id = asset.id
            if not quote.image_alt:
                quote.image_alt = f"Quote graphic in the “{job.template_name}” design"
    if job.options.get("save_to_library") and not usage_ok:
        item.warnings = [
            *item.warnings,
            "Not saved to the Media Library: the quote's rights and review don't allow "
            "downloads or social use yet.",
        ][:5]
    item.status, item.error = "done", ""


def run_step(
    job: QuoteImageJob,
    actor: User | None,
    *,
    seconds: float = STEP_SECONDS,
    max_items: int = STEP_ITEMS,
) -> QuoteImageJob:
    """Process a few items, then return (call again until the job is finished)."""
    if job.status not in ("queued", "running"):
        return job
    now = _now()
    if job.status == "queued":
        job.status, job.started_at = "running", now
    job.heartbeat_at = now
    db.session.commit()
    deadline = time.monotonic() + seconds
    processed = 0
    while processed < max_items and time.monotonic() < deadline:
        item = db.session.scalar(
            select(QuoteImageJobItem)
            .where(QuoteImageJobItem.job_id == job.id, QuoteImageJobItem.status == "pending")
            .order_by(QuoteImageJobItem.id)
            .limit(1)
        )
        if item is None:
            break
        claimed = db.session.execute(
            update(QuoteImageJobItem)
            .where(
                QuoteImageJobItem.id == item.id,
                QuoteImageJobItem.status == "pending",
                QuoteImageJobItem.attempts == item.attempts,
            )
            .values(attempts=QuoteImageJobItem.attempts + 1)
        ).rowcount
        if not claimed:
            db.session.rollback()
            continue
        db.session.refresh(item)
        try:
            _process_item(job, item, actor)
        except Exception as exc:  # noqa: BLE001 - one bad item never stops the job
            db.session.rollback()
            item = db.session.get(QuoteImageJobItem, item.id)
            job = db.session.get(QuoteImageJob, job.id)
            current_app.logger.exception("quote image item %s failed", item.id)
            item.status = "pending" if item.attempts < MAX_ATTEMPTS else "failed"
            item.error = f"Unexpected error ({type(exc).__name__})."
        db.session.commit()
        processed += 1
    _refresh_counts(job)
    db.session.commit()
    return job


def _refresh_counts(job: QuoteImageJob) -> None:
    counts = dict(
        db.session.execute(
            select(QuoteImageJobItem.status, func.count())
            .where(QuoteImageJobItem.job_id == job.id)
            .group_by(QuoteImageJobItem.status)
        ).all()
    )
    job.done = counts.get("done", 0)
    job.failed = counts.get("failed", 0) + counts.get("skipped", 0)
    if job.status == "running" and not counts.get("pending"):
        job.finished_at = _now()
        job.status = "completed" if not job.failed else ("partial" if job.done else "failed")
        audit_service.record(
            "quote_image_job.finished",
            "quote_image_job",
            job.id,
            details={"done": job.done, "failed": job.failed},
        )


def retry_failed(job: QuoteImageJob, actor: User) -> QuoteImageJob:
    require(actor, "media")
    n = db.session.execute(
        update(QuoteImageJobItem)
        .where(QuoteImageJobItem.job_id == job.id, QuoteImageJobItem.status == "failed")
        .values(status="pending", attempts=0, error="")
    ).rowcount
    if n:
        job.status, job.finished_at = "running", None
        _refresh_counts(job)
    return job


def cancel(job: QuoteImageJob, actor: User) -> QuoteImageJob:
    require(actor, "media")
    if job.status in ("queued", "running"):
        db.session.execute(
            update(QuoteImageJobItem)
            .where(QuoteImageJobItem.job_id == job.id, QuoteImageJobItem.status == "pending")
            .values(status="cancelled")
        )
        job.status, job.finished_at = "cancelled", _now()
        audit_service.record("quote_image_job.cancelled", "quote_image_job", job.id, actor=actor)
    return job


def item_file(job: QuoteImageJob, item_id: int) -> tuple[bytes, str, str]:
    item = db.session.get(QuoteImageJobItem, item_id)
    if item is None or item.job_id != job.id or item.status != "done":
        raise NotFoundError("Image not found.")
    fmt = job.options.get("format", "png")
    data = get_storage().read(_key(job, item, EXT[fmt]), public=False)
    mime = {"png": "image/png", "jpeg": "image/jpeg", "webp": "image/webp"}[fmt]
    slug = item.quote.slug[:60] if item.quote else "quote"
    return data, mime, f"{slug}-{item.size_key}.{EXT[fmt]}"


def zip_job(job: QuoteImageJob) -> bytes:
    fmt = job.options.get("format", "png")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:
        names: set[str] = set()
        manifest = ["file,quote_id,size,quote_text"]
        for item in db.session.scalars(
            select(QuoteImageJobItem)
            .where(QuoteImageJobItem.job_id == job.id, QuoteImageJobItem.status == "done")
            .order_by(QuoteImageJobItem.id)
        ):
            try:
                data = get_storage().read(_key(job, item, EXT[fmt]), public=False)
            except OSError:
                continue
            slug = item.quote.slug[:60] if item.quote else f"quote-{item.quote_id}"
            name = f"{slug}-{item.size_key}.{EXT[fmt]}"
            n = 2
            while name in names:
                name = f"{slug}-{item.size_key}-{n}.{EXT[fmt]}"
                n += 1
            names.add(name)
            zf.writestr(name, data)
            from ..exports import csv_cell

            manifest.append(
                ",".join(
                    csv_cell(v)
                    for v in (
                        name,
                        str(item.quote_id or ""),
                        item.size_key,
                        item.quote.text if item.quote else "",
                    )
                )
            )
        zf.writestr("manifest.csv", "\n".join(manifest) + "\n")
    return buf.getvalue()


def delete_job(job: QuoteImageJob, actor: User) -> None:
    require(actor, "media")
    if job.status in ("queued", "running"):
        raise ValidationError("Cancel the job before deleting it.")
    _delete_files(job)
    audit_service.record("quote_image_job.deleted", "quote_image_job", job.id, actor=actor)
    db.session.delete(job)


def _delete_files(job: QuoteImageJob) -> None:
    fmt = job.options.get("format", "png")
    storage = get_storage()
    for item in db.session.scalars(
        select(QuoteImageJobItem).where(QuoteImageJobItem.job_id == job.id)
    ):
        with contextlib.suppress(OSError):  # best effort
            storage.delete(_key(job, item, EXT[fmt]), public=False)


def prune() -> int:
    """Delete finished jobs (and their private files) past the retention period, and
    reset items stuck in a step that died. Media Library assets are kept."""
    cutoff = _now() - timedelta(days=_cfg("QUOTE_IMAGE_JOB_RETENTION_DAYS", 14))
    removed = 0
    for job in db.session.scalars(
        select(QuoteImageJob).where(
            QuoteImageJob.status.in_(("completed", "partial", "failed", "cancelled")),
            QuoteImageJob.finished_at < cutoff,
        )
    ):
        _delete_files(job)
        db.session.delete(job)
        removed += 1
    stale = _now() - STALE
    for job in db.session.scalars(
        select(QuoteImageJob).where(
            QuoteImageJob.status == "running", QuoteImageJob.heartbeat_at < stale
        )
    ):
        _refresh_counts(job)
    return removed


def run_pending(limit_seconds: float = 50.0) -> dict[str, int]:
    """CLI / timer entry point: work through queued and running jobs for a while."""
    deadline = time.monotonic() + limit_seconds
    steps = 0
    while time.monotonic() < deadline:
        job = db.session.scalar(
            select(QuoteImageJob)
            .where(QuoteImageJob.status.in_(("queued", "running")))
            .order_by(QuoteImageJob.created_at)
            .limit(1)
        )
        if job is None:
            break
        run_step(job, None, seconds=min(STEP_SECONDS, deadline - time.monotonic()))
        steps += 1
    return {"steps": steps}


def media_asset_public(asset_id: int) -> bool:
    asset = db.session.get(MediaAsset, asset_id)
    return bool(asset and asset.visibility == "public")
