"""Free public product samples, kept apart from paid files.

A sample (an excerpt PDF, a sample chapter EPUB, an audio clip) is its own record,
``ProductSample``, never a ``ProductFile``: it is not part of any purchase, entitlement or
download allowance, and the public sample address can only ever serve sample records.
Files are validated exactly like paid files (content sniffing, PDF structure inspection),
stored in private storage under ``samples/`` and streamed only while the product is
published and the file passed the malware scan (when a scanner is configured).
"""

from __future__ import annotations

import secrets
from pathlib import Path
from typing import Any

from flask import Response, current_app, send_file
from sqlalchemy import select

from ...auth.permissions import Permission as P
from ...commerce.files import FileRejected, safe_display_name, validate_file
from ...extensions import db
from ...models import Product, ProductSample, User
from ...storage import StorageError
from ...storage.private_files import get_private_storage
from ...utils.errors import ConflictError, NotFoundError, ValidationError
from .. import audit_service
from ..serializers import iso
from .product_admin import _require, _text
from .product_files import StorageUnavailableError, _limits, scanner_configured

SAMPLE_FORMATS = ("pdf", "epub", "mp3", "m4a")
MAX_SAMPLES = 3
MAX_SAMPLE_MB = 25


def sample_dict(sample: ProductSample) -> dict[str, Any]:
    return {
        "id": sample.id,
        "public_id": sample.public_id,
        "title": sample.title,
        "format": sample.file_format.upper(),
        "size_bytes": sample.size_bytes,
        "original_filename": sample.original_filename,
        "scan_status": sample.scan_status,
        "created_at": iso(sample.created_at),
    }


def samples_for(product: Product) -> list[ProductSample]:
    return list(
        db.session.scalars(
            select(ProductSample)
            .where(ProductSample.product_id == product.id)
            .order_by(ProductSample.id)
        )
    )


def public_samples(product: Product) -> list[dict[str, Any]]:
    return [
        {
            "id": s.public_id,
            "title": s.title,
            "format": s.file_format.upper(),
            "size_bytes": s.size_bytes,
            "url": f"/api/v1/shop/products/{product.slug}/samples/{s.public_id}",
        }
        for s in samples_for(product)
        if s.deliverable
    ]


def upload(product: Product, upload_file, actor: User, *, title: str | None) -> ProductSample:
    _require(actor, P.PRODUCTS_MANAGE_FILES)
    if product.status == "archived":
        raise ConflictError("Restore this product before adding samples.")
    if upload_file is None or not getattr(upload_file, "filename", ""):
        raise ValidationError(details={"file": ["Choose a file to upload."]})
    if len(samples_for(product)) >= MAX_SAMPLES:
        raise ValidationError(details={"file": [f"A product can have {MAX_SAMPLES} samples."]})
    errors: dict[str, Any] = {}
    title = _text(
        title or Path(safe_display_name(upload_file.filename)).stem,
        "title",
        200,
        errors,
        required=True,
    )
    if errors:
        raise ValidationError(details=errors)
    storage = get_private_storage()
    limits = {**_limits(), "max_bytes": MAX_SAMPLE_MB * 1024 * 1024, "formats": SAMPLE_FORMATS}
    try:
        tmp, size, digest = storage.receive(upload_file.stream, limits["max_bytes"])
    except StorageError as exc:
        if str(exc) == "too_large":
            raise ValidationError(
                details={"file": [f"Samples can be at most {MAX_SAMPLE_MB} MB."]}
            ) from None
        raise StorageUnavailableError() from None
    try:
        report = validate_file(tmp, upload_file.filename, limits)
        sample = ProductSample(
            public_id=secrets.token_hex(8),
            product_id=product.id,
            title=title,
            storage_key=(
                f"samples/{secrets.token_hex(8)}/{secrets.token_hex(16)}"
                f"{report.format.extensions[0]}"
            ),
            original_filename=safe_display_name(upload_file.filename),
            file_format=report.format.key,
            mime_type=report.format.mime_type,
            size_bytes=size,
            sha256=digest,
            scan_status="pending" if scanner_configured() else "not_configured",
            created_by_id=actor.id,
        )
        db.session.add(sample)
        db.session.flush()
        storage.commit(tmp, sample.storage_key)
    except FileRejected as exc:
        storage.discard(tmp)
        raise ValidationError("The file was not accepted.", details={"file": [str(exc)]}) from None
    except BaseException:
        storage.discard(tmp)
        raise
    audit_service.record(
        "product_sample.added",
        "product",
        product.id,
        actor=actor,
        details={"sample": sample.public_id, "format": sample.file_format, "size": size},
    )
    return sample


def remove(product: Product, sample_id: int, actor: User) -> None:
    _require(actor, P.PRODUCTS_MANAGE_FILES)
    sample = db.session.get(ProductSample, sample_id)
    if sample is None or sample.product_id != product.id:
        raise NotFoundError("Sample not found.")
    key = sample.storage_key
    db.session.delete(sample)
    audit_service.record(
        "product_sample.removed",
        "product",
        product.id,
        actor=actor,
        details={"sample": sample.public_id},
    )
    db.session.commit()
    try:
        get_private_storage().delete(key)
    except (OSError, StorageError, AttributeError):
        current_app.logger.warning("Could not remove sample file %s", key)


def serve(product: Product | None, sample_public_id: str) -> Response:
    """Stream a sample of a published product. Only sample records are reachable here."""
    if product is None or product.status != "published":
        raise NotFoundError("Sample not found.")
    sample = db.session.scalar(
        select(ProductSample).where(
            ProductSample.public_id == sample_public_id, ProductSample.product_id == product.id
        )
    )
    if sample is None or not sample.deliverable:
        raise NotFoundError("Sample not found.")
    path = get_private_storage().path(sample.storage_key)
    if not path.is_file():
        raise NotFoundError("Sample not found.")
    audio = sample.file_format in ("mp3", "m4a")
    response = send_file(
        path,
        mimetype=sample.mime_type,
        as_attachment=not audio,
        download_name=f"{product.slug}-sample.{sample.file_format}",
        conditional=True,
        max_age=0,
    )
    response.headers["Cache-Control"] = "public, max-age=300"
    response.headers["X-Robots-Tag"] = "noindex"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response
