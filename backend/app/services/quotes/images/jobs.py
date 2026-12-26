"""Image Studio: saved templates, previews and batch generation jobs.

**How jobs run.** A job is a row per (quote, size). A dedicated background worker
(``flask quotes image-worker``, the ``…-quote-images`` systemd service) renders them; no
browser page needs to stay open and API requests never render batch images.

* *Claiming.* The worker takes one item at a time with a conditional update
  (``pending → processing``, with a lease owner and expiry), so concurrent workers can never
  render the same item twice.
* *Recovery.* A worker that is stopped or crashes mid-render leaves an expired lease; the
  item goes back to the queue (or fails after ``MAX_ATTEMPTS``). Restarts resume where the
  queue stands.
* *Retries.* Unexpected errors and time-outs are retried with back-off (30 s, 60 s, …) up to
  ``MAX_ATTEMPTS``; "text does not fit" is final (it would fail again). Admins can retry
  failed items.
* *Limits.* Each item has a time limit (``QUOTE_IMAGE_ITEM_SECONDS``); the storage quota
  (``QUOTE_IMAGE_STORAGE_MB``) and minimum free disk space (``QUOTE_IMAGE_MIN_FREE_MB``) are
  checked before **each** file is written. When either is reached the job pauses and can be
  resumed. CPU, memory and I/O priority are limited by the systemd unit.
* *Cancellation.* Cancelling stops new items at once; an item already rendering is
  discarded when it finishes.
* *Rights.* Only quotes whose rights and review allow downloads or social use can be
  rendered in a job, and this is checked again before each item and before every download.

**Storage.** Exact output files (PNG/JPEG/WebP) are kept privately for the job's ZIP
(``quote-images/job-<id>/…``) and deleted after ``QUOTE_IMAGE_JOB_RETENTION_DAYS``. With
"save to Media Library", each image is also added as a Media Library asset and linked to
its quote (``QuoteImage``), which also keeps it out of the unused-media report.
"""

from __future__ import annotations

import contextlib
import io
import os
import re
import shutil
import signal
import socket
import threading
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
    SiteSetting,
    User,
)
from ....storage import get_storage
from ....utils.errors import NotFoundError, ValidationError
from ... import audit_service
from ...serializers import iso
from ..library import attribution_line, require, usage_permissions
from . import presets, render

MAX_QUOTES = 200
MAX_SIZES = 5
MAX_ITEMS = 600
MAX_ACTIVE_JOBS = 3
MAX_ATTEMPTS = 3
BACKOFF_SECONDS = 30
WORKER_KEY = "quotes.image_worker"
WORKER_STALE = timedelta(minutes=2)
ACTIVE = ("queued", "running", "paused")
RIGHTS_MESSAGE = (
    "The quote's rights or review don't allow graphics for distribution (downloads or social use)."
)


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
        "pending": max(0, job.total - job.done - job.failed - _cancelled(job)),
        "cancelled": _cancelled(job),
        "bytes_written": job.bytes_written,
        "error": job.error,
        "created_by": job.created_by.display_name if job.created_by else None,
        "created_at": iso(job.created_at),
        "started_at": iso(job.started_at),
        "finished_at": iso(job.finished_at),
        "zip_available": job.done > 0,
        "progress": round(100 * (job.done + job.failed) / job.total) if job.total else 0,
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
                "next_attempt_at": iso(i.next_attempt_at) if i.status == "pending" else None,
                "error": i.error,
                "warnings": i.warnings,
                "media_asset_id": i.media_asset_id,
                "url": f"/api/v1/admin/quotes-studio/image-jobs/{job.id}/items/{i.id}/file"
                if i.status == "done" and may_render(i.quote)
                else None,
                "withheld": i.status == "done" and not may_render(i.quote),
            }
            for i in db.session.scalars(
                select(QuoteImageJobItem)
                .where(QuoteImageJobItem.job_id == job.id)
                .order_by(QuoteImageJobItem.id)
            )
        ]
    return data


def _cancelled(job: QuoteImageJob) -> int:
    if job.status != "cancelled":
        return 0
    return int(
        db.session.scalar(
            select(func.count()).where(
                QuoteImageJobItem.job_id == job.id, QuoteImageJobItem.status == "cancelled"
            )
        )
        or 0
    )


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
    active = db.session.scalar(select(func.count()).where(QuoteImageJob.status.in_(ACTIVE)))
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
    if problem := space_problem(0):
        raise ValidationError(problem)
    quotes = {q.id: q for q in db.session.scalars(select(Quote).where(Quote.id.in_(ids)))}
    missing = [i for i in ids if i not in quotes]
    if missing:
        raise ValidationError(f"Quotes not found: {missing[:10]}.")
    refused = [q for q in quotes.values() if not may_render(q)]
    if refused:
        raise ValidationError(
            f"{len(refused)} of the chosen quotes can't be made into graphics yet: "
            + RIGHTS_MESSAGE,
            details={
                "quotes": [
                    f"{q.text[:80]} ({q.rights_status}, {q.approval_status})" for q in refused[:20]
                ]
            },
        )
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


def lease_length() -> timedelta:
    """How long a claim lasts: longer than the per-item time limit, so a live worker never
    loses an item it is still rendering."""
    seconds = max(_cfg("QUOTE_IMAGE_LEASE_SECONDS", 180), _cfg("QUOTE_IMAGE_ITEM_SECONDS", 60) + 30)
    return timedelta(seconds=seconds)


def worker_name() -> str:
    return f"{socket.gethostname()[:50]}:{os.getpid()}"


def may_render(quote: Quote | None) -> bool:
    """Graphics for distribution need rights that allow downloads or social use."""
    if quote is None or quote.status == "archived":
        return False
    allowed = usage_permissions(quote)
    return bool(allowed["downloads"] or allowed["social"])


# ---- limits ------------------------------------------------------------------------------


def quota_bytes() -> int:
    return _cfg("QUOTE_IMAGE_STORAGE_MB", 1024) * 1024 * 1024


def _free_bytes() -> int | None:
    root = current_app.config.get("MEDIA_ROOT")
    if not root:
        return None
    with contextlib.suppress(OSError):
        return shutil.disk_usage(root).free
    return None


def space_problem(extra: int) -> str | None:
    """Why ``extra`` more bytes can't be written now (quota or disk), or None."""
    if storage_used() + max(extra, 1) > quota_bytes():
        return (
            "The Image Studio storage quota is full "
            f"({_cfg('QUOTE_IMAGE_STORAGE_MB', 1024)} MB): delete old jobs or download and "
            "delete finished ones, then resume."
        )
    free = _free_bytes()
    min_free = _cfg("QUOTE_IMAGE_MIN_FREE_MB", 2048) * 1024 * 1024
    if free is not None and free - extra < min_free:
        return "The server is low on disk space, so image generation is paused."
    return None


class ItemTimeout(Exception):
    pass


@contextlib.contextmanager
def _time_limit(seconds: int):
    """Abort a render that takes too long (worker main thread only; elsewhere a no-op)."""
    if seconds <= 0 or threading.current_thread() is not threading.main_thread():
        yield
        return

    def _expired(_signum, _frame):
        raise ItemTimeout()

    previous = signal.signal(signal.SIGALRM, _expired)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


# ---- claiming and recovery ---------------------------------------------------------------


def recover_expired(now: datetime | None = None) -> int:
    """Items whose worker stopped mid-render go back to the queue (or fail when out of
    attempts). Safe to run from any process at any time."""
    now = now or _now()
    stale = list(
        db.session.scalars(
            select(QuoteImageJobItem).where(
                QuoteImageJobItem.status == "processing",
                QuoteImageJobItem.lease_expires_at < now,
            )
        )
    )
    for item in stale:
        if item.attempts >= MAX_ATTEMPTS:
            item.status = "failed"
            item.error = (
                f"The worker stopped while rendering this image ({item.attempts} attempts)."
            )
        else:
            item.status, item.next_attempt_at = "pending", now
            item.error = "Resumed after the worker stopped."
        item.lease_owner = item.lease_expires_at = None
    jobs = {i.job_id for i in stale}
    for job_id in jobs:
        job = db.session.get(QuoteImageJob, job_id)
        if job is not None:
            _refresh_counts(job)
    if stale:
        db.session.commit()
    return len(stale)


def claim(worker: str, now: datetime | None = None) -> QuoteImageJobItem | None:
    """Take the next ready item. Only one worker can win each item."""
    now = now or _now()
    candidates = db.session.scalars(
        select(QuoteImageJobItem.id)
        .join(QuoteImageJob, QuoteImageJob.id == QuoteImageJobItem.job_id)
        .where(
            QuoteImageJob.status.in_(("queued", "running")),
            QuoteImageJobItem.status == "pending",
            (QuoteImageJobItem.next_attempt_at.is_(None))
            | (QuoteImageJobItem.next_attempt_at <= now),
        )
        .order_by(QuoteImageJob.created_at, QuoteImageJob.id, QuoteImageJobItem.id)
        .limit(5)
    ).all()
    for item_id in candidates:
        won = db.session.execute(
            update(QuoteImageJobItem)
            .where(QuoteImageJobItem.id == item_id, QuoteImageJobItem.status == "pending")
            .values(
                status="processing",
                lease_owner=worker,
                lease_expires_at=now + lease_length(),
                attempts=QuoteImageJobItem.attempts + 1,
            )
            .execution_options(synchronize_session=False)
        ).rowcount
        if won:
            db.session.commit()
            item = db.session.get(QuoteImageJobItem, item_id)
            db.session.refresh(item)
            return item
        db.session.rollback()
    return None


def _still_mine(item_id: int, worker: str) -> QuoteImageJobItem | None:
    db.session.expire_all()
    item = db.session.get(QuoteImageJobItem, item_id)
    if item is None or item.status != "processing" or item.lease_owner != worker:
        return None
    return item


def _release(item: QuoteImageJobItem) -> None:
    item.lease_owner = item.lease_expires_at = None


def _retry_later(item: QuoteImageJobItem, error: str, now: datetime) -> None:
    _release(item)
    if item.attempts >= MAX_ATTEMPTS:
        item.status, item.error = "failed", f"{error} (gave up after {item.attempts} attempts)"
    else:
        item.status, item.error = "pending", error
        item.next_attempt_at = now + timedelta(
            seconds=BACKOFF_SECONDS * 2 ** max(0, item.attempts - 1)
        )


# ---- processing --------------------------------------------------------------------------


def process_one(worker: str | None = None) -> bool:
    """Claim and process one item. Returns False when nothing was ready."""
    worker = worker or worker_name()
    item = claim(worker)
    if item is None:
        return False
    job = db.session.get(QuoteImageJob, item.job_id)
    now = _now()
    if job.status == "queued":
        job.status, job.started_at = "running", now
    job.heartbeat_at = now
    db.session.commit()
    item_id, job_id = item.id, job.id
    quote = item.quote
    if quote is None:
        item.status, item.error = "skipped", "The quote was deleted."
        _release(item)
        _finish(job_id)
        return True
    if not may_render(quote):
        item.status, item.error = "skipped", RIGHTS_MESSAGE
        _release(item)
        _finish(job_id)
        return True
    text, attribution = _quote_text(quote)
    design, size_key, quote_key = dict(job.design), item.size_key, f"{quote.id}"
    fmt = job.options.get("format", "png")
    try:
        with _time_limit(_cfg("QUOTE_IMAGE_ITEM_SECONDS", 60)):
            result = render.render(
                design,
                text,
                attribution,
                presets.size_of(size_key),
                day=date.today(),
                seed_key=quote_key,
            )
            data, _mime = result.encode(fmt)
            png = result.encode("png")[0] if job.options.get("save_to_library") else b""
    except render.DoesNotFit as exc:
        db.session.rollback()
        if item := _still_mine(item_id, worker):
            item.status, item.error = "failed", str(exc)[:500]
            _release(item)
        _finish(job_id)
        return True
    except ItemTimeout:
        db.session.rollback()
        if item := _still_mine(item_id, worker):
            _retry_later(item, "Rendering took too long.", _now())
        _finish(job_id)
        return True
    except Exception as exc:  # noqa: BLE001 - one bad item never stops the queue
        db.session.rollback()
        current_app.logger.exception("quote image item %s failed", item_id)
        if item := _still_mine(item_id, worker):
            _retry_later(item, f"Unexpected error ({type(exc).__name__}).", _now())
        _finish(job_id)
        return True
    # Write only if the item is still ours and the job wasn't cancelled or paused meanwhile.
    item = _still_mine(item_id, worker)
    if item is None:
        return True
    job = db.session.get(QuoteImageJob, job_id)
    if job.status == "cancelled":
        item.status, item.error = "cancelled", ""
        _release(item)
        _finish(job_id)
        return True
    if not may_render(item.quote):  # rights changed while rendering
        item.status, item.error = "skipped", RIGHTS_MESSAGE
        _release(item)
        _finish(job_id)
        return True
    if problem := space_problem(len(data)):
        item.status, item.attempts = "pending", max(0, item.attempts - 1)
        _release(item)
        job.status, job.error = "paused", problem[:500]
        audit_service.record("quote_image_job.paused", "quote_image_job", job.id)
        db.session.commit()
        return True
    get_storage().save(_key(job, item, EXT[fmt]), data, public=False)
    item.bytes_written = len(data)
    job.bytes_written += len(data)
    item.warnings = result.warnings[:5]
    if job.options.get("save_to_library"):
        error = _save_to_library(job, item, png)
        if error:
            _retry_later(item, error, _now())
            _finish(job_id)
            return True
    item.status, item.error = "done", ""
    _release(item)
    _finish(job_id)
    return True


def _save_to_library(job: QuoteImageJob, item: QuoteImageJobItem, png: bytes) -> str | None:
    from ...admin.media_admin import Written, upload

    quote = item.quote
    uploader = job.created_by
    if uploader is None:
        return "The job's creator no longer exists."
    written = Written()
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
        return exc.message[:500]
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
    db.session.flush()
    from .rights import sync_quote

    sync_quote(quote, reason="generated")  # stays private until the quote is live
    return None


def _finish(job_id: int) -> None:
    job = db.session.get(QuoteImageJob, job_id)
    if job is not None:
        job.heartbeat_at = _now()
        _refresh_counts(job)
    db.session.commit()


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
    open_items = counts.get("pending", 0) + counts.get("processing", 0)
    if job.status in ("queued", "running") and not open_items:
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
        .where(
            QuoteImageJobItem.job_id == job.id,
            QuoteImageJobItem.status.in_(("failed", "skipped")),
        )
        .values(status="pending", attempts=0, error="", next_attempt_at=None)
        .execution_options(synchronize_session=False)
    ).rowcount
    if n:
        if job.status != "paused":
            job.status, job.finished_at = "running", None
        job.error = ""
        _refresh_counts(job)
        audit_service.record(
            "quote_image_job.retried", "quote_image_job", job.id, actor=actor, details={"n": n}
        )
    return job


def resume(job: QuoteImageJob, actor: User) -> QuoteImageJob:
    require(actor, "media")
    if job.status != "paused":
        raise ValidationError("Only paused jobs can be resumed.")
    if problem := space_problem(0):
        raise ValidationError(problem)
    job.status, job.error, job.finished_at = "running", "", None
    audit_service.record("quote_image_job.resumed", "quote_image_job", job.id, actor=actor)
    return job


def cancel(job: QuoteImageJob, actor: User) -> QuoteImageJob:
    require(actor, "media")
    if job.status in ACTIVE:
        db.session.execute(
            update(QuoteImageJobItem)
            .where(QuoteImageJobItem.job_id == job.id, QuoteImageJobItem.status == "pending")
            .values(status="cancelled")
            .execution_options(synchronize_session=False)
        )
        job.status, job.finished_at = "cancelled", _now()
        audit_service.record("quote_image_job.cancelled", "quote_image_job", job.id, actor=actor)
    return job


def _downloadable(item: QuoteImageJobItem) -> bool:
    return item.status == "done" and may_render(item.quote)


def item_file(job: QuoteImageJob, item_id: int) -> tuple[bytes, str, str]:
    item = db.session.get(QuoteImageJobItem, item_id)
    if item is None or item.job_id != job.id or item.status != "done":
        raise NotFoundError("Image not found.")
    if not may_render(item.quote):
        raise ValidationError(RIGHTS_MESSAGE)
    fmt = job.options.get("format", "png")
    data = get_storage().read(_key(job, item, EXT[fmt]), public=False)
    mime = {"png": "image/png", "jpeg": "image/jpeg", "webp": "image/webp"}[fmt]
    slug = item.quote.slug[:60] if item.quote else "quote"
    return data, mime, f"{slug}-{item.size_key}.{EXT[fmt]}"


def zip_job(job: QuoteImageJob) -> bytes:
    """The job's ZIP as bytes (small jobs and tests; downloads use ``zip_job_file``)."""
    handle = zip_job_file(job)
    try:
        return handle.read()
    finally:
        handle.close()


def zip_job_file(job: QuoteImageJob):
    """Finished images whose quotes still allow distribution, plus a manifest, written to
    a temporary file (a 600-image job is hundreds of MB: it is never held in memory) and
    returned rewound for streaming. Images withheld since they were made are listed in the
    manifest, not included."""
    import tempfile

    from ..exports import csv_cell

    fmt = job.options.get("format", "png")
    buf = tempfile.SpooledTemporaryFile(max_size=16 * 1024 * 1024)  # noqa: SIM115 - returned
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED, allowZip64=True) as zf:
        names: set[str] = set()
        manifest = ["file,quote_id,size,status,quote_text"]
        for item in db.session.scalars(
            select(QuoteImageJobItem)
            .where(QuoteImageJobItem.job_id == job.id, QuoteImageJobItem.status == "done")
            .order_by(QuoteImageJobItem.id)
        ):
            text = item.quote.text if item.quote else ""
            if not _downloadable(item):
                manifest.append(
                    ",".join(
                        csv_cell(v)
                        for v in ("", str(item.quote_id or ""), item.size_key, "withheld", text)
                    )
                )
                continue
            try:
                data = get_storage().read(_key(job, item, EXT[fmt]), public=False)
            except OSError:
                continue
            slug = item.quote.slug[:60]
            name = f"{slug}-{item.size_key}.{EXT[fmt]}"
            n = 2
            while name in names:
                name = f"{slug}-{item.size_key}-{n}.{EXT[fmt]}"
                n += 1
            names.add(name)
            zf.writestr(name, data)
            manifest.append(
                ",".join(
                    csv_cell(v)
                    for v in (name, str(item.quote_id or ""), item.size_key, "included", text)
                )
            )
        zf.writestr("manifest.csv", "\n".join(manifest) + "\n")
    buf.seek(0)
    return buf


def delete_job(job: QuoteImageJob, actor: User) -> None:
    require(actor, "media")
    if job.status in ("queued", "running"):
        raise ValidationError("Cancel the job before deleting it.")
    if db.session.scalar(
        select(func.count()).where(
            QuoteImageJobItem.job_id == job.id, QuoteImageJobItem.status == "processing"
        )
    ):
        raise ValidationError("An image of this job is being rendered; try again in a minute.")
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
    recover items whose worker stopped. Media Library assets are never deleted."""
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
    db.session.commit()
    recover_expired()
    return removed


# ---- the background worker ---------------------------------------------------------------


def beat(worker: str, state: str = "running", **extra: Any) -> None:
    row = db.session.get(SiteSetting, WORKER_KEY)
    if row is None:
        row = SiteSetting(key=WORKER_KEY)
        db.session.add(row)
    row.value = {
        "worker": worker,
        "state": state,
        "at": iso(_now()),
        "release": current_app.config.get("RELEASE_ID") or "",
        **extra,
    }
    db.session.commit()


def worker_status() -> dict[str, Any]:
    row = db.session.get(SiteSetting, WORKER_KEY)
    value = dict(row.value) if row is not None and isinstance(row.value, dict) else {}
    seen = None
    with contextlib.suppress(TypeError, ValueError):
        seen = datetime.fromisoformat(value.get("at", "").replace("Z", "+00:00"))
    alive = bool(seen and value.get("state") == "running" and _now() - seen < WORKER_STALE)
    queued = db.session.scalar(
        select(func.count()).where(
            QuoteImageJobItem.status.in_(("pending", "processing")),
            QuoteImageJobItem.job_id.in_(
                select(QuoteImageJob.id).where(QuoteImageJob.status.in_(("queued", "running")))
            ),
        )
    )
    return {
        "alive": alive,
        "state": value.get("state") or "never_started",
        "last_seen": value.get("at"),
        "release": value.get("release", ""),
        "queued_items": int(queued or 0),
    }


def check_writable() -> list[str]:
    """Problems that would stop the worker writing files (checked at start-up)."""
    problems = []
    storage = get_storage()
    probe = f"quote-images/probe-{os.getpid()}.tmp"
    for public in (False, True):
        try:
            storage.save(probe, b"ok", public=public)
            storage.delete(probe, public=public)
        except Exception as exc:  # noqa: BLE001
            where = "public" if public else "private"
            problems.append(f"{where} media storage is not writable ({type(exc).__name__})")
    return problems


class _Stop:
    requested = False


def run_worker(
    *,
    interval: float = 5.0,
    once: bool = False,
    max_items: int | None = None,
    log=print,
) -> dict[str, int]:
    """Run until SIGTERM/SIGINT (or, with ``once``, until the queue is empty). The current
    item always finishes or is released, so a stop never loses work."""
    worker = worker_name()
    stop = _Stop()

    def _request_stop(_signum, _frame):
        stop.requested = True

    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, _request_stop)
        signal.signal(signal.SIGINT, _request_stop)
    processed = 0
    last_beat = last_prune = last_recover = 0.0
    recover_expired()
    beat(worker)
    while not stop.requested:
        now = time.monotonic()
        if now - last_recover > 30:
            # Images claimed by a worker that died are queued again once their lease ends.
            with contextlib.suppress(Exception):
                recover_expired()
            last_recover = now
        if now - last_prune > 3600:
            with contextlib.suppress(Exception):
                from .rights import reconcile

                removed = prune()
                reconcile()
                if removed:
                    log(f"pruned {removed} expired job(s)")
            last_prune = now
        if now - last_beat > 30:
            beat(worker)
            last_beat = now
        try:
            did = process_one(worker)
        except Exception:  # noqa: BLE001 - keep the worker alive; the lease recovers it
            db.session.rollback()
            current_app.logger.exception("quote image worker step failed")
            did = False
            time.sleep(interval)
        if did:
            processed += 1
            if max_items and processed >= max_items:
                break
            continue
        if once:
            break
        db.session.remove()
        for _ in range(int(max(1, interval * 10))):
            if stop.requested:
                break
            time.sleep(0.1)
    beat(worker, "stopped")
    return {"processed": processed}


def media_asset_public(asset_id: int) -> bool:
    asset = db.session.get(MediaAsset, asset_id)
    return bool(asset and asset.visibility == "public")
