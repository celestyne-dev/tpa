"""Public learning paths (/learning-paths…) and the learner's own paths (/account/learning-paths…).

Public data is published paths only (prerendered). Learner routes need a signed-in customer;
starting a path never enrols in its programmes or grants access to them.
"""

from __future__ import annotations

from flask import request
from flask_restful import Resource

from ..auth.customer_session import current_customer, require_customer
from ..extensions import db, limiter
from ..services import learning_paths
from ..utils.responses import success


class LearningPathListResource(Resource):
    def get(self):
        args = {k: v for k, v in request.args.items() if len(v) <= 120}
        items, meta = learning_paths.list_public(args)
        return success(items, meta)


class LearningPathDetailResource(Resource):
    def get(self, slug: str):
        return success(learning_paths.public_detail(learning_paths.published_by_slug(slug)))


class MyLearningPathsResource(Resource):
    @require_customer
    def get(self):
        data = learning_paths.my_paths(current_customer())
        db.session.commit()
        return success(data)


class MyLearningPathResource(Resource):
    method_decorators = {"post": [limiter.limit("20 per minute")]}

    @require_customer
    def get(self, slug: str):
        data = learning_paths.progress_for(
            current_customer(), learning_paths.published_by_slug(slug)
        )
        db.session.commit()
        return success(data)

    @require_customer
    def post(self, slug: str):
        path = learning_paths.published_by_slug(slug)
        _row, created = learning_paths.start(current_customer(), path)
        data = learning_paths.progress_for(current_customer(), path)
        db.session.commit()
        return success(data, status=201 if created else 200)


PUBLIC_LEARNING_PATH_ROUTES = [
    (LearningPathListResource, "/learning-paths"),
    (LearningPathDetailResource, "/learning-paths/<string:slug>"),
    (MyLearningPathsResource, "/account/learning-paths"),
    (MyLearningPathResource, "/account/learning-paths/<string:slug>"),
]
