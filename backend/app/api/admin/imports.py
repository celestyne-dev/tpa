"""Publishing Studio imports (/api/v1/admin/imports) and article export/duplicate."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from flask import Response, request
from flask_jwt_extended import current_user
from flask_restful import Resource
from marshmallow import Schema, fields, validate

from ...auth.decorators import require_any_permission, require_permission
from ...auth.permissions import Permission as P
from ...extensions import db
from ...services import audit_service
from ...services.admin import article_admin
from ...services.imports import engine
from ...services.imports.package import MAX_PACKAGE_BYTES, MAX_TEXT_BYTES
from ...utils.errors import NotFoundError, ValidationError
from ...utils.responses import success
from .._validation import load_body

TEMPLATES = Path(__file__).resolve().parents[2] / "data" / "import_templates"


def _signed_in():
    """Any signed-in CMS user; each import kind checks its own permissions."""
    return require_any_permission(
        P.ARTICLES_CREATE,
        P.COURSES_CREATE,
        P.PRODUCTS_CREATE,
        P.NEWSLETTERS_CREATE,
        P.PAGES_CREATE,
        P.ARTICLES_VIEW,
        P.COURSES_VIEW,
        P.PRODUCTS_VIEW,
    )


class _ItemOverride(Schema):
    index = fields.Integer(required=True, validate=validate.Range(min=0, max=10000))
    slug = fields.String(validate=validate.Length(max=200))
    skip = fields.Boolean(load_default=False)


class CommitSchema(Schema):
    items = fields.List(fields.Nested(_ItemOverride), load_default=list)
    allow_duplicate = fields.Boolean(load_default=False)


class ImportKindsResource(Resource):
    @_signed_in()
    def get(self):
        return success(engine.available_kinds(current_user))


class ImportListResource(Resource):
    @_signed_in()
    def get(self):
        page = max(1, min(request.args.get("page", 1, type=int) or 1, 1000))
        return success(engine.list_jobs(current_user, page=page))


class ImportPreviewResource(Resource):
    """Upload (multipart ``file``) or paste (JSON ``text``) a package and preview it."""

    @_signed_in()
    def post(self):
        if request.content_length and request.content_length > MAX_PACKAGE_BYTES + 64 * 1024:
            raise ValidationError("The package is larger than 25 MB.")
        if request.mimetype == "multipart/form-data":
            kind = request.form.get("kind", "")
            upload = request.files.get("file")
            if upload is None:
                raise ValidationError("Choose a file to import.", details={"file": ["Required."]})
            data = upload.read(MAX_PACKAGE_BYTES + 1)
            job = engine.preview(kind, current_user, data=data, filename=upload.filename or "")
        else:
            body = request.get_json(silent=True) or {}
            text = body.get("text")
            if not isinstance(text, str) or not text.strip():
                raise ValidationError(
                    "Paste the content to import.", details={"text": ["Required."]}
                )
            if len(text) > MAX_TEXT_BYTES:
                raise ValidationError("Pasted text is larger than 1 MB.")
            name = str(body.get("filename") or "pasted.md")[:200]
            job = engine.preview(str(body.get("kind", "")), current_user, text=text, filename=name)
        db.session.commit()
        return success(engine.job_dict(job, current_user), status=201)


class ImportResource(Resource):
    @_signed_in()
    def get(self, import_id: int):
        return success(engine.job_dict(engine.get_job(import_id, current_user), current_user))


class ImportCommitResource(Resource):
    @_signed_in()
    def post(self, import_id: int):
        job = engine.commit(import_id, current_user, load_body(CommitSchema()))
        return success(engine.job_dict(job, current_user))


class ImportCancelResource(Resource):
    @_signed_in()
    def post(self, import_id: int):
        return success(engine.job_dict(engine.cancel(import_id, current_user), current_user))


class ImportUndoResource(Resource):
    @_signed_in()
    def post(self, import_id: int):
        return success(engine.job_dict(engine.undo(import_id, current_user), current_user))


def _template_bytes(name: str) -> tuple[bytes, str]:
    if "/" in name or "\\" in name or name.startswith("."):
        raise NotFoundError("Template not found.")
    path = TEMPLATES / name
    if path.is_file():
        mime = {
            ".md": "text/markdown; charset=utf-8",
            ".json": "application/json",
            ".yaml": "application/yaml",
            ".csv": "text/csv; charset=utf-8",
        }.get(path.suffix, "application/octet-stream")
        return path.read_bytes(), mime
    if name.endswith(".zip") and (folder := TEMPLATES / name[:-4]).is_dir():
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for file in sorted(folder.rglob("*")):
                if file.is_file():
                    archive.write(file, f"{name[:-4]}/{file.relative_to(folder).as_posix()}")
        return buffer.getvalue(), "application/zip"
    raise NotFoundError("Template not found.")


class ImportTemplateResource(Resource):
    @_signed_in()
    def get(self, name: str):
        data, mime = _template_bytes(name)
        response = Response(data, mimetype=mime)
        response.headers["Content-Disposition"] = f'attachment; filename="{name}"'
        return response


class ArticleExportResource(Resource):
    @require_any_permission(P.ARTICLES_VIEW, P.ARTICLES_EDIT_OWN, P.ARTICLES_EDIT_ANY)
    def get(self, article_id: int):
        from ...services.imports.articles import article_export

        article = article_admin.get_article_for(article_id, current_user)
        fmt = request.args.get("format", "markdown")
        if fmt not in ("markdown", "json", "csv"):
            raise ValidationError("format must be markdown, json or csv.")
        if fmt == "csv":
            if article.content_type != "quotes":
                raise ValidationError("CSV exports are for quote collections.")
            from ...services.imports.exports import quotes_csv

            filename, content = quotes_csv(article)
            mime = "text/csv; charset=utf-8"
        else:
            filename, mime, content = article_export(article, fmt)
        audit_service.record(
            "article.exported", "article", article.id, actor=current_user, details={"format": fmt}
        )
        db.session.commit()
        response = Response(content, mimetype=mime)
        response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response


def _attachment(filename: str, data, mime: str) -> Response:
    response = Response(data, mimetype=mime)
    response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.headers["Cache-Control"] = "no-store"
    return response


class CourseExportResource(Resource):
    @require_permission(P.COURSES_EDIT)
    def get(self, course_id: int):
        from ...services.courses import admin as course_admin
        from ...services.imports.exports import programme_export

        course = course_admin.get_course(course_id)
        filename, data = programme_export(course)
        audit_service.record("course.exported", "course", course.id, actor=current_user)
        db.session.commit()
        return _attachment(filename, data, "application/zip")


class ProductExportResource(Resource):
    @require_permission(P.PRODUCTS_EDIT)
    def get(self, product_id: int):
        from ...services.commerce import product_admin
        from ...services.imports.exports import product_export

        product = product_admin.get_product(product_id)
        filename, data = product_export(product, current_user)
        audit_service.record("product.exported", "product", product.id, actor=current_user)
        db.session.commit()
        return _attachment(filename, data, "application/zip")


class ArticleDuplicateResource(Resource):
    @require_permission(P.ARTICLES_CREATE)
    def post(self, article_id: int):
        from ...services.imports.articles import duplicate_article

        article = article_admin.get_article_for(article_id, current_user)
        copy = duplicate_article(article, current_user)
        db.session.commit()
        return success(article_admin.admin_detail(copy, current_user), status=201)


class BulkPublishCheckResource(Resource):
    """Readiness of a selection (nothing changes)."""

    @require_any_permission(P.ARTICLES_PUBLISH, P.COURSES_PUBLISH)
    def post(self):
        from ...services import bulk_publishing

        body = request.get_json(silent=True) or {}
        return success(bulk_publishing.check(body.get("items"), current_user))


class BulkPublishResource(Resource):
    """Publish or schedule a confirmed selection; per-item results."""

    @require_any_permission(P.ARTICLES_PUBLISH, P.COURSES_PUBLISH)
    def post(self):
        from ...services import bulk_publishing

        body = request.get_json(silent=True) or {}
        return success(bulk_publishing.publish(body, current_user))


class MediaBulkUpdateResource(Resource):
    @require_permission(P.MEDIA_EDIT)
    def post(self):
        from ...services import studio_tools

        return success(
            studio_tools.bulk_media_update(request.get_json(silent=True) or {}, current_user)
        )


class MediaDuplicatesResource(Resource):
    @require_permission(P.MEDIA_VIEW)
    def get(self):
        from ...services import studio_tools

        return success(studio_tools.duplicate_media())


class PublishingCalendarResource(Resource):
    @_signed_in()
    def get(self):
        from datetime import datetime

        from ...services import studio_tools

        raw = request.args.get("from")
        start = None
        if raw:
            try:
                start = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            except ValueError as exc:
                raise ValidationError("from must be an ISO date.") from exc
            if start.tzinfo is None:
                from datetime import UTC

                start = start.replace(tzinfo=UTC)
        days = request.args.get("days", 42, type=int) or 42
        return success(studio_tools.calendar(current_user, start, days))


IMPORT_ROUTES = [
    (MediaBulkUpdateResource, "/admin/media/bulk-update"),
    (MediaDuplicatesResource, "/admin/media/duplicates"),
    (PublishingCalendarResource, "/admin/studio/calendar"),
    (BulkPublishCheckResource, "/admin/bulk-publish/check"),
    (BulkPublishResource, "/admin/bulk-publish"),
    (ImportKindsResource, "/admin/imports/kinds"),
    (ImportListResource, "/admin/imports"),
    (ImportPreviewResource, "/admin/imports/preview"),
    (ImportTemplateResource, "/admin/imports/templates/<string:name>"),
    (ImportResource, "/admin/imports/<int:import_id>"),
    (ImportCommitResource, "/admin/imports/<int:import_id>/commit"),
    (ImportCancelResource, "/admin/imports/<int:import_id>/cancel"),
    (ImportUndoResource, "/admin/imports/<int:import_id>/undo"),
    (ArticleExportResource, "/admin/articles/<int:article_id>/export"),
    (ArticleDuplicateResource, "/admin/articles/<int:article_id>/duplicate"),
    (CourseExportResource, "/admin/courses/<int:course_id>/export"),
    (ProductExportResource, "/admin/products/<int:product_id>/export"),
]
