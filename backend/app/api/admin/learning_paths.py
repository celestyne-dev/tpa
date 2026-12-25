"""Admin API for learning paths (/api/v1/admin/learning-paths…).

Every resource requires ``courses.view``; the service checks the specific course
permission for each action (create, edit, publish, archive).
"""

from __future__ import annotations

from flask import Response, request
from flask_jwt_extended import current_user
from flask_restful import Resource

from ...auth.decorators import require_permission
from ...auth.permissions import Permission as P
from ...extensions import db
from ...services import learning_paths as paths
from ...services.courses import admin as course_admin
from ...utils.errors import NotFoundError, ValidationError
from ...utils.responses import success
from .courses import _page_args


def _body() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValidationError("Send a JSON object in the request body.")
    return data


class PathListResource(Resource):
    @require_permission(P.COURSES_VIEW)
    def get(self):
        items, meta = paths.list_paths(_page_args())
        return success(items, meta | {"can": paths.can(current_user)})

    @require_permission(P.COURSES_VIEW)
    def post(self):
        path = paths.create(_body(), current_user)
        db.session.commit()
        return success(paths.path_detail(path, current_user), status=201)


class PathCourseSearchResource(Resource):
    @require_permission(P.COURSES_VIEW)
    def get(self):
        return success(paths.course_choices(request.args.get("q", "")[:100]))


class PathResource(Resource):
    @require_permission(P.COURSES_VIEW)
    def get(self, path_id: int):
        return success(paths.path_detail(paths.get_path(path_id), current_user))

    @require_permission(P.COURSES_VIEW)
    def patch(self, path_id: int):
        path = paths.update(paths.get_path(path_id), _body(), current_user)
        db.session.commit()
        return success(paths.path_detail(path, current_user))

    @require_permission(P.COURSES_VIEW)
    def delete(self, path_id: int):
        paths.delete(paths.get_path(path_id), current_user)
        db.session.commit()
        return success({"deleted": True})


class PathActionResource(Resource):
    ACTIONS = {
        "publish": lambda p, body: paths.publish(p, body, current_user),
        "unpublish": lambda p, body: paths.unpublish(p, current_user),
        "archive": lambda p, body: paths.archive(p, current_user),
        "restore": lambda p, body: paths.restore(p, current_user),
    }

    @require_permission(P.COURSES_VIEW)
    def post(self, path_id: int, action: str):
        path = paths.get_path(path_id)
        if action == "duplicate":
            copy = paths.duplicate(path, current_user)
            db.session.commit()
            return success(paths.path_detail(copy, current_user), status=201)
        handler = self.ACTIONS.get(action)
        if handler is None:
            raise NotFoundError("Unknown action.")
        handler(path, request.get_json(silent=True) or {})
        db.session.commit()
        return success(paths.path_detail(path, current_user))


class PathPreviewResource(Resource):
    """The public page as it would look (unpublished programmes are left out, as there)."""

    @require_permission(P.COURSES_VIEW)
    def get(self, path_id: int):
        return success(paths.public_detail(paths.get_path(path_id)))


class PathExportResource(Resource):
    @require_permission(P.COURSES_VIEW)
    def get(self, path_id: int):
        from ...services.imports.learning_paths import export_markdown

        course_admin.require(current_user, P.COURSES_EDIT)
        path = paths.get_path(path_id)
        return Response(
            export_markdown(path),
            mimetype="text/markdown",
            headers={
                "Content-Disposition": f'attachment; filename="{path.slug}.md"',
                "Cache-Control": "no-store",
            },
        )


class CoursePathUsageResource(Resource):
    @require_permission(P.COURSES_VIEW)
    def get(self, course_id: int):
        return success(paths.paths_using(course_admin.get_course(course_id)))


LEARNING_PATH_ADMIN_ROUTES = [
    (PathListResource, "/admin/learning-paths"),
    (PathCourseSearchResource, "/admin/learning-paths/courses"),
    (PathResource, "/admin/learning-paths/<int:path_id>"),
    (PathPreviewResource, "/admin/learning-paths/<int:path_id>/preview"),
    (PathExportResource, "/admin/learning-paths/<int:path_id>/export"),
    (PathActionResource, "/admin/learning-paths/<int:path_id>/<string:action>"),
    (CoursePathUsageResource, "/admin/courses/<int:course_id>/learning-paths"),
]
