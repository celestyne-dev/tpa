"""Admin API for saved content templates (/api/v1/admin/templates…).

Any CMS user who may create at least one content type; the service then limits every
template to the types the user may create, and editing to the owner (or ``users.manage``
for shared templates). System templates are read-only.
"""

from __future__ import annotations

from flask import Response, request
from flask_jwt_extended import current_user
from flask_restful import Resource

from ...auth.decorators import require_any_permission
from ...auth.permissions import Permission as P
from ...extensions import db, limiter
from ...services import content_templates as templates
from ...utils.errors import NotFoundError, ValidationError
from ...utils.responses import success


def _editors():
    return require_any_permission(
        P.ARTICLES_CREATE, P.COURSES_CREATE, P.PRODUCTS_CREATE, P.NEWSLETTERS_CREATE, P.PAGES_CREATE
    )


def _body() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValidationError("Send a JSON object in the request body.")
    return data


class ContentTemplateListResource(Resource):
    @_editors()
    def get(self):
        args = {k: v for k, v in request.args.items() if len(v) <= 120}
        return success(templates.list_templates(current_user, args))

    @_editors()
    def post(self):
        t = templates.create(_body(), current_user)
        db.session.commit()
        return success(templates.template_dict(t, current_user, full=True), status=201)


class ContentTemplateSaveFromResource(Resource):
    @_editors()
    def post(self):
        t = templates.save_from(_body(), current_user)
        db.session.commit()
        return success(templates.template_dict(t, current_user, full=True), status=201)


class ContentTemplateImportResource(Resource):
    @_editors()
    def post(self):
        upload = request.files.get("file")
        text = (
            upload.read(600 * 1024).decode("utf-8", "replace")
            if upload
            else (_body().get("text") or "")
        )
        t = templates.import_json(text, current_user)
        db.session.commit()
        return success(templates.template_dict(t, current_user, full=True), status=201)


class ContentTemplateResource(Resource):
    @_editors()
    def get(self, ref: str):
        return success(templates.detail(ref, current_user))

    @_editors()
    def patch(self, ref: str):
        t = templates.update(ref, _body(), current_user)
        db.session.commit()
        return success(templates.template_dict(t, current_user, full=True))


class ContentTemplateActionResource(Resource):
    method_decorators = {"post": [limiter.limit("30 per minute")]}

    @_editors()
    def post(self, ref: str, action: str):
        body = request.get_json(silent=True) or {}
        if action == "use":
            return success(templates.use(ref, body, current_user), status=201)
        if action == "duplicate":
            t = templates.duplicate(ref, current_user, body.get("name"))
        elif action in ("archive", "restore"):
            t = templates.set_status(ref, action == "archive", current_user)
        else:
            raise NotFoundError("Unknown action.")
        db.session.commit()
        return success(templates.template_dict(t, current_user, full=True))


class ContentTemplateExportResource(Resource):
    @_editors()
    def get(self, ref: str):
        name, text = templates.export_json(ref, current_user)
        return Response(
            text,
            mimetype="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="{name}"',
                "Cache-Control": "no-store",
            },
        )


TEMPLATE_ADMIN_ROUTES = [
    (ContentTemplateListResource, "/admin/templates"),
    (ContentTemplateSaveFromResource, "/admin/templates/from-content"),
    (ContentTemplateImportResource, "/admin/templates/import"),
    (ContentTemplateResource, "/admin/templates/<string:ref>"),
    (ContentTemplateExportResource, "/admin/templates/<string:ref>/export"),
    (ContentTemplateActionResource, "/admin/templates/<string:ref>/<string:action>"),
]
