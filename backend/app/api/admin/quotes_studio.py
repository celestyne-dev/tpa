"""Admin API for Quotes Studio (/api/v1/admin/quotes-studio/…).

Every resource requires ``articles.view``; the services check the specific permission
for each action (create, edit, approve, publish, archive, delete, seo, media, social).
"""

from __future__ import annotations

import base64
import json
from datetime import date, timedelta

from flask import Response, request, send_file
from flask_jwt_extended import current_user
from flask_restful import Resource

from ...auth.decorators import require_permission
from ...auth.permissions import Permission as P
from ...extensions import db, limiter
from ...models import Article
from ...services.quotes import (
    collections,
    daily,
    events,
    exports,
    home,
    library,
    links,
    quality,
    social,
    terms,
)
from ...services.quotes.images import jobs, presets
from ...utils.errors import NotFoundError, ValidationError
from ...utils.responses import success

VIEW = P.ARTICLES_VIEW


def _body() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValidationError("Send a JSON object in the request body.")
    return data


def _args() -> dict:
    return {k: v[: 1000 if k == "ids" else 160] for k, v in request.args.items()}


def _file(content: bytes | str, mime: str, filename: str) -> Response:
    return Response(
        content,
        mimetype=mime,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


def _day(name: str, default: date) -> date:
    raw = request.args.get(name)
    if not raw:
        return default
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise ValidationError(details={name: ["Use YYYY-MM-DD."]}) from None


# ---- overview, quality, authors, analytics ---------------------------------------------


class QSOverviewResource(Resource):
    @require_permission(VIEW)
    def get(self):
        return success(quality.overview(), {"can": library.can(current_user)})


class QSQualityResource(Resource):
    @require_permission(VIEW)
    def get(self):
        return success(quality.report())


class QSLinkCheckResource(Resource):
    decorators = [limiter.limit("6 per minute")]

    @require_permission(VIEW)
    def post(self):
        library.require(current_user, "edit")
        ids = _body().get("quote_ids")
        return success(quality.check_links(ids if isinstance(ids, list) else None))


class QSAuthorsResource(Resource):
    @require_permission(VIEW)
    def get(self):
        return success(quality.authors())


class QSAnalyticsResource(Resource):
    @require_permission(VIEW)
    def get(self):
        library.require(current_user, "analytics", "Quote analytics need analytics.view.")
        try:
            days = int(request.args.get("days") or 30)
        except ValueError:
            days = 30
        return success(events.report(days))


# ---- quotes ---------------------------------------------------------------------------


class QSQuoteListResource(Resource):
    @require_permission(VIEW)
    def get(self):
        items, meta = library.list_quotes(_args())
        return success(items, meta | {"can": library.can(current_user)})

    @require_permission(VIEW)
    def post(self):
        data = _body()
        collection_id = data.pop("add_to_collection", None)
        quote = library.create(data, current_user)
        if isinstance(collection_id, int):
            _append_to_collection(collection_id, [quote.id])
        db.session.commit()
        return success(library.detail(quote, current_user), status=201)


def _append_to_collection(collection_id: int, quote_ids: list[int]) -> None:
    from ...services.admin import article_admin

    article = article_admin.get_article_for(collection_id, current_user)
    if article.content_type != "quotes":
        raise ValidationError("That isn't a quote collection.")
    body = list(article.body or [])
    existing = set(collections.quote_ids(body))
    items = [{"quote_id": q, "highlight": False} for q in quote_ids if q not in existing]
    if not items:
        return
    if (
        body
        and body[-1].get("type") == "quote_list"
        and len(body[-1]["items"]) + len(items) <= collections.MAX_QUOTE_LIST_ITEMS
    ):
        body[-1] = {**body[-1], "items": body[-1]["items"] + items}
    else:
        body.append({"type": "quote_list", "items": items})
    article_admin.update_article(
        article, {"body": body}, current_user, summary="Added quotes from Quotes Studio"
    )


class QSQuoteCheckResource(Resource):
    """Duplicate check while typing (exact and near duplicates)."""

    decorators = [limiter.limit("120 per minute")]

    @require_permission(VIEW)
    def post(self):
        data = _body()
        exclude = data.get("exclude_id") if isinstance(data.get("exclude_id"), int) else None
        return success(library.duplicates(str(data.get("text") or "")[:1200], exclude_id=exclude))


class QSQuoteBulkResource(Resource):
    @require_permission(VIEW)
    def post(self):
        data = _body()
        action = data.get("action")
        if action == "add_to_collection":
            ids = data.get("ids")
            if not isinstance(ids, list) or not isinstance(data.get("collection_id"), int):
                raise ValidationError("Choose quotes and a collection.")
            _append_to_collection(data["collection_id"], [i for i in ids if isinstance(i, int)])
            db.session.commit()
            return success({"ok": len(ids), "failed": 0, "results": []})
        result = library.bulk(action, data.get("ids"), data, current_user)
        db.session.commit()
        return success(result)


class QSQuoteResource(Resource):
    @require_permission(VIEW)
    def get(self, quote_id: int):
        return success(library.detail(library.get_quote(quote_id), current_user))

    @require_permission(VIEW)
    def patch(self, quote_id: int):
        quote = library.update(library.get_quote(quote_id), _body(), current_user)
        db.session.commit()
        return success(library.detail(quote, current_user))

    @require_permission(VIEW)
    def delete(self, quote_id: int):
        library.delete(library.get_quote(quote_id), current_user)
        db.session.commit()
        return success({"deleted": True})


class QSQuoteActionResource(Resource):
    @require_permission(VIEW)
    def post(self, quote_id: int, action: str):
        quote = library.get_quote(quote_id)
        body = request.get_json(silent=True) or {}
        if action == "duplicate":
            copy = library.duplicate(quote, current_user)
            db.session.commit()
            return success(library.detail(copy, current_user), status=201)
        handlers = {
            "submit": lambda: library.submit(quote, current_user),
            "approve": lambda: library.review(
                quote, "approved", str(body.get("note") or ""), current_user
            ),
            "request-changes": lambda: library.review(
                quote, "changes_requested", str(body.get("note") or ""), current_user
            ),
            "publish": lambda: library.publish(quote, body, current_user),
            "unpublish": lambda: library.unpublish(quote, current_user),
            "archive": lambda: library.archive(quote, current_user),
            "restore": lambda: library.restore(quote, current_user),
            "apply-changes": lambda: library.apply_changes(
                quote, current_user, str(body.get("note") or "")
            ),
            "discard-changes": lambda: library.discard_changes(quote, current_user),
        }
        handler = handlers.get(action)
        if handler is None:
            raise NotFoundError("Unknown action.")
        handler()
        db.session.commit()
        return success(library.detail(quote, current_user))


class QSQuoteRevisionsResource(Resource):
    @require_permission(VIEW)
    def get(self, quote_id: int):
        library.require(
            current_user, "revisions", "Viewing revisions needs articles.view_revisions."
        )
        return success(library.revisions(library.get_quote(quote_id)))

    @require_permission(VIEW)
    def post(self, quote_id: int):
        version = _body().get("version")
        if not isinstance(version, int):
            raise ValidationError("Choose a revision.")
        quote = library.restore_revision(library.get_quote(quote_id), version, current_user)
        db.session.commit()
        return success(library.detail(quote, current_user))


class QSLinkTargetsResource(Resource):
    @require_permission(VIEW)
    def get(self):
        kind = request.args.get("type", "article")
        if kind not in links.TYPE_LABELS:
            raise ValidationError("Unknown type.")
        return success(links.search_targets(kind, request.args.get("q", "")))


class QSCollectionLinksResource(Resource):
    @require_permission(VIEW)
    def get(self, collection_id: int):
        return success(links.describe(library.links_of("collection", collection_id)))

    @require_permission(VIEW)
    def put(self, collection_id: int):
        library.require(current_user, "edit")
        article = db.session.get(Article, collection_id)
        if article is None or article.content_type != "quotes":
            raise NotFoundError("Collection not found.")
        library.set_links("collection", collection_id, _body().get("links"))
        db.session.commit()
        return success(links.describe(library.links_of("collection", collection_id)))


# ---- taxonomies ------------------------------------------------------------------------


class QSTermListResource(Resource):
    @require_permission(VIEW)
    def get(self):
        return success(terms.list_terms(request.args.get("kind") or None))

    @require_permission(VIEW)
    def post(self):
        term = terms.create(_body(), current_user)
        db.session.commit()
        return success(terms.admin_dict(term), status=201)


class QSTermResource(Resource):
    @require_permission(VIEW)
    def patch(self, term_id: int):
        term = terms.update(terms.get_term(term_id), _body(), current_user)
        db.session.commit()
        return success(terms.admin_dict(term))

    @require_permission(VIEW)
    def delete(self, term_id: int):
        terms.delete(terms.get_term(term_id), current_user)
        db.session.commit()
        return success({"deleted": True})


class QSTermActionResource(Resource):
    @require_permission(VIEW)
    def post(self, term_id: int, action: str):
        term = terms.get_term(term_id)
        if action not in ("archive", "restore"):
            raise NotFoundError("Unknown action.")
        terms.set_status(term, "archived" if action == "archive" else "active", current_user)
        db.session.commit()
        return success(terms.admin_dict(term))


class QSTermReorderResource(Resource):
    @require_permission(VIEW)
    def post(self):
        data = _body()
        terms.reorder(data.get("kind"), data.get("ids"), current_user)
        db.session.commit()
        return success(terms.list_terms(data.get("kind")))


class QSTermLinksResource(Resource):
    @require_permission(VIEW)
    def put(self, term_id: int):
        library.require(current_user, "taxonomy", "Managing quote categories needs topics.manage.")
        terms.get_term(term_id)
        library.set_links("term", term_id, _body().get("links"))
        db.session.commit()
        return success(links.describe(library.links_of("term", term_id)))

    @require_permission(VIEW)
    def get(self, term_id: int):
        return success(links.describe(library.links_of("term", term_id)))


# ---- daily -------------------------------------------------------------------------------


class QSDailyCalendarResource(Resource):
    @require_permission(VIEW)
    def get(self):
        start = _day("from", daily.today().replace(day=1))
        end = _day("to", start + timedelta(days=41))
        return success(daily.calendar(request.args.get("kind", "quote"), start, end))


class QSDailyEntryResource(Resource):
    @require_permission(VIEW)
    def put(self):
        data = _body()
        entry = daily.schedule(
            data.get("kind", "quote"),
            data.get("day"),
            data.get("quote_id"),
            current_user,
            note=str(data.get("note") or ""),
            replace=data.get("replace") is True,
            allow_repeat=data.get("allow_repeat") is True,
        )
        db.session.commit()
        return success({"id": entry.id, "day": entry.day.isoformat()})

    @require_permission(VIEW)
    def delete(self):
        daily.unschedule(request.args.get("kind", "quote"), request.args.get("day"), current_user)
        db.session.commit()
        return success({"deleted": True})


class QSDailyMoveResource(Resource):
    @require_permission(VIEW)
    def post(self):
        data = _body()
        entry = daily.move(
            data.get("kind", "quote"),
            data.get("from"),
            data.get("to"),
            current_user,
            replace=data.get("replace") is True,
        )
        db.session.commit()
        return success({"id": entry.id, "day": entry.day.isoformat()})


class QSDailyFillResource(Resource):
    @require_permission(VIEW)
    def post(self):
        data = _body()
        result = daily.fill(
            data.get("kind", "quote"),
            data.get("from"),
            data.get("to"),
            current_user,
            overwrite=data.get("overwrite") is True,
        )
        db.session.commit()
        return success(result)


class QSDailySettingsResource(Resource):
    @require_permission(VIEW)
    def get(self):
        return success(daily.settings() | {"today": daily.today().isoformat()})

    @require_permission(VIEW)
    def put(self):
        result = daily.update_settings(_body(), current_user)
        db.session.commit()
        return success(result | {"today": daily.today().isoformat()})


# ---- homepage settings -----------------------------------------------------------------


class QSHomeConfigResource(Resource):
    @require_permission(VIEW)
    def get(self, page: str):
        return success(home.config(page))

    @require_permission(VIEW)
    def put(self, page: str):
        result = home.update_config(page, _body(), current_user)
        db.session.commit()
        return success(result)


# ---- collections: analysis / extraction ---------------------------------------------------


class QSCollectionAnalysisResource(Resource):
    @require_permission(VIEW)
    def get(self, collection_id: int):
        article = db.session.get(Article, collection_id)
        if article is None or article.content_type != "quotes":
            raise NotFoundError("Collection not found.")
        return success(collections.analyse(article))


class QSExtractionPackageResource(Resource):
    """A reviewable tpa.quote-library/1 file proposing records (nothing is written)."""

    @require_permission(VIEW)
    def post(self):
        data = _body()
        ids = data.get("collection_ids")
        if not isinstance(ids, list) or not ids or len(ids) > 50:
            raise ValidationError("Choose between 1 and 50 collections.")
        from sqlalchemy import select

        articles = list(
            db.session.scalars(
                select(Article).where(Article.id.in_(ids), Article.content_type == "quotes")
            )
        )
        doc = collections.extraction_package(
            articles, include_ambiguous=data.get("include_ambiguous") is True
        )
        return success(doc)


# ---- exports -----------------------------------------------------------------------------


class QSExportResource(Resource):
    @require_permission(VIEW)
    def get(self, what: str):
        args = _args()
        if "ids" in request.args:
            args["ids"] = [int(i) for i in request.args.get("ids", "").split(",") if i.isdigit()][
                :5000
            ]
        stamp = date.today().isoformat()
        if what == "quotes.csv":
            return _file(
                exports.quotes_csv(args), "text/csv; charset=utf-8", f"tpa-quotes-{stamp}.csv"
            )
        if what == "quotes.json":
            return _file(
                json.dumps(exports.quotes_json(args), indent=2, ensure_ascii=False),
                "application/json",
                f"tpa-quotes-{stamp}.json",
            )
        if what == "affirmations.csv":
            return _file(
                exports.quotes_csv({**args, "kind": "affirmations"}),
                "text/csv; charset=utf-8",
                f"tpa-affirmations-{stamp}.csv",
            )
        if what == "affirmations.json":
            return _file(
                json.dumps(
                    exports.quotes_json({**args, "kind": "affirmations"}),
                    indent=2,
                    ensure_ascii=False,
                ),
                "application/json",
                f"tpa-affirmations-{stamp}.json",
            )
        if what in ("daily.csv", "daily.json"):
            kind = (
                request.args.get("kind")
                if request.args.get("kind") in ("quote", "affirmation")
                else None
            )
            if what == "daily.csv":
                return _file(
                    exports.daily_csv(kind),
                    "text/csv; charset=utf-8",
                    f"tpa-daily-schedule-{stamp}.csv",
                )
            return _file(
                json.dumps(exports.daily_json(kind), indent=2, ensure_ascii=False),
                "application/json",
                f"tpa-daily-schedule-{stamp}.json",
            )
        raise NotFoundError("Unknown export.")


class QSCollectionExportResource(Resource):
    @require_permission(VIEW)
    def get(self, collection_id: int, fmt: str):
        article = db.session.get(Article, collection_id)
        if article is None or article.content_type != "quotes":
            raise NotFoundError("Collection not found.")
        if fmt == "json":
            return _file(
                json.dumps(exports.collection_json(article), indent=2, ensure_ascii=False),
                "application/json",
                f"{article.slug}.json",
            )
        if fmt == "md":
            return _file(
                exports.collection_markdown(article),
                "text/markdown; charset=utf-8",
                f"{article.slug}.md",
            )
        if fmt == "zip":
            return _file(exports.collection_zip(article), "application/zip", f"{article.slug}.zip")
        raise NotFoundError("Unknown format.")


# ---- Image Studio ----------------------------------------------------------------------


class QSImageOptionsResource(Resource):
    @require_permission(VIEW)
    def get(self):
        return success(
            {
                "presets": presets.preset_list(),
                "sizes": [
                    {"key": k, "width": w, "height": h, "label": label}
                    for k, (w, h, label) in presets.SIZES.items()
                ],
                "formats": list(presets.FORMATS),
                "fonts": [{"key": k, "label": v} for k, v in presets.FONTS.items()],
                "textures": list(presets.TEXTURES),
                "illustrations": list(presets.ILLUSTRATIONS),
                "positions": list(presets.POSITIONS),
                "limits": {
                    "quotes": jobs.MAX_QUOTES,
                    "sizes": jobs.MAX_SIZES,
                    "items": jobs.MAX_ITEMS,
                    "custom_min": presets.MIN_SIDE,
                    "custom_max": presets.MAX_SIDE,
                },
                "storage_used": jobs.storage_used(),
            }
        )


class QSImagePreviewResource(Resource):
    decorators = [limiter.limit("90 per minute")]

    @require_permission(VIEW)
    def post(self):
        png, warnings, info = jobs.preview(_body(), current_user)
        return success(
            {
                "image": ("data:image/png;base64," + base64.b64encode(png).decode())
                if png
                else None,
                "warnings": warnings,
                **info,
            }
        )


class QSImageTemplateListResource(Resource):
    @require_permission(VIEW)
    def get(self):
        return success(jobs.list_templates(request.args.get("archived") == "true"))

    @require_permission(VIEW)
    def post(self):
        t = jobs.save_template(_body(), current_user)
        db.session.commit()
        return success(jobs.template_dict(t), status=201)


class QSImageTemplateImportResource(Resource):
    @require_permission(VIEW)
    def post(self):
        t = jobs.import_template(_body(), current_user)
        db.session.commit()
        return success(jobs.template_dict(t), status=201)


class QSImageTemplateResource(Resource):
    @require_permission(VIEW)
    def get(self, template_id: int):
        return success(jobs.template_dict(jobs.get_template(template_id)))

    @require_permission(VIEW)
    def put(self, template_id: int):
        t = jobs.save_template(_body(), current_user, jobs.get_template(template_id))
        db.session.commit()
        return success(jobs.template_dict(t))


class QSImageTemplateActionResource(Resource):
    @require_permission(VIEW)
    def post(self, template_id: int, action: str):
        t = jobs.get_template(template_id)
        if action == "duplicate":
            copy = jobs.save_template(
                {
                    "name": f"{t.name} (copy)"[:120],
                    "base_preset": t.base_preset,
                    "design": jobs.resolve_design(t.id)[2],
                },
                current_user,
            )
            db.session.commit()
            return success(jobs.template_dict(copy), status=201)
        if action not in ("archive", "restore"):
            raise NotFoundError("Unknown action.")
        jobs.set_template_status(t, "archived" if action == "archive" else "active", current_user)
        db.session.commit()
        return success(jobs.template_dict(t))


class QSImageTemplateExportResource(Resource):
    @require_permission(VIEW)
    def get(self, ref: str):
        key = int(ref) if ref.isdigit() else ref
        doc = jobs.export_template(key)
        return _file(json.dumps(doc, indent=2), "application/json", "quote-image-template.json")


class QSImageJobListResource(Resource):
    decorators = [limiter.limit("20 per minute", methods=["POST"])]

    @require_permission(VIEW)
    def get(self):
        return success({"jobs": jobs.list_jobs(), "worker": jobs.worker_status()})

    @require_permission(VIEW)
    def post(self):
        job = jobs.create_job(_body(), current_user)
        db.session.commit()
        return success(jobs.job_dict(job), status=201)


class QSImageJobResource(Resource):
    @require_permission(VIEW)
    def get(self, job_id: int):
        return success(jobs.job_dict(jobs.get_job(job_id), with_items=True))

    @require_permission(VIEW)
    def delete(self, job_id: int):
        jobs.delete_job(jobs.get_job(job_id), current_user)
        db.session.commit()
        return success({"deleted": True})


class QSImageJobActionResource(Resource):
    decorators = [limiter.limit("120 per minute")]

    @require_permission(VIEW)
    def post(self, job_id: int, action: str):
        job = jobs.get_job(job_id)
        if action == "retry":
            jobs.retry_failed(job, current_user)
        elif action == "cancel":
            jobs.cancel(job, current_user)
        elif action == "resume":
            jobs.resume(job, current_user)
        else:
            raise NotFoundError("Unknown action.")
        db.session.commit()
        return success(jobs.job_dict(job, with_items=True))


class QSImageJobZipResource(Resource):
    @require_permission(VIEW)
    def get(self, job_id: int):
        job = jobs.get_job(job_id)
        handle = jobs.zip_job_file(job)
        response = send_file(
            handle,
            mimetype="application/zip",
            as_attachment=True,
            download_name=f"quote-images-job-{job.id}.zip",
            max_age=0,
        )
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response


class QSImageJobItemFileResource(Resource):
    @require_permission(VIEW)
    def get(self, job_id: int, item_id: int):
        data, mime, name = jobs.item_file(jobs.get_job(job_id), item_id)
        return _file(data, mime, name)


# ---- social drafts ---------------------------------------------------------------------


class QSSocialDraftListResource(Resource):
    @require_permission(VIEW)
    def get(self):
        return success(social.list_drafts(_args()))

    @require_permission(VIEW)
    def post(self):
        data = _body()
        quote = library.get_quote(
            data.pop("quote_id", 0) if isinstance(data.get("quote_id"), int) else 0
        )
        draft = social.create(quote, data, current_user)
        db.session.commit()
        return success(social.draft_dict(draft), status=201)


class QSSocialDraftResource(Resource):
    @require_permission(VIEW)
    def patch(self, draft_id: int):
        draft = social.update(social.get_draft(draft_id), _body(), current_user)
        db.session.commit()
        return success(social.draft_dict(draft))


class QSSocialDraftActionResource(Resource):
    @require_permission(VIEW)
    def post(self, draft_id: int, action: str):
        draft = social.get_draft(draft_id)
        if action == "queue":
            social.queue(draft, request.get_json(silent=True) or {}, current_user)
        elif action == "discard":
            social.discard(draft, current_user)
        else:
            raise NotFoundError("Unknown action.")
        db.session.commit()
        return success(social.draft_dict(draft))


QUOTES_STUDIO_ADMIN_ROUTES = [
    (QSOverviewResource, "/admin/quotes-studio/overview"),
    (QSQualityResource, "/admin/quotes-studio/quality"),
    (QSLinkCheckResource, "/admin/quotes-studio/quality/check-links"),
    (QSAuthorsResource, "/admin/quotes-studio/authors"),
    (QSAnalyticsResource, "/admin/quotes-studio/analytics"),
    (QSQuoteListResource, "/admin/quotes-studio/quotes"),
    (QSQuoteCheckResource, "/admin/quotes-studio/quotes/check"),
    (QSQuoteBulkResource, "/admin/quotes-studio/quotes/bulk"),
    (QSQuoteResource, "/admin/quotes-studio/quotes/<int:quote_id>"),
    (QSQuoteRevisionsResource, "/admin/quotes-studio/quotes/<int:quote_id>/revisions"),
    (QSQuoteActionResource, "/admin/quotes-studio/quotes/<int:quote_id>/<string:action>"),
    (QSLinkTargetsResource, "/admin/quotes-studio/link-targets"),
    (QSCollectionLinksResource, "/admin/quotes-studio/collections/<int:collection_id>/links"),
    (QSCollectionAnalysisResource, "/admin/quotes-studio/collections/<int:collection_id>/analysis"),
    (
        QSCollectionExportResource,
        "/admin/quotes-studio/collections/<int:collection_id>/export.<string:fmt>",
    ),
    (QSExtractionPackageResource, "/admin/quotes-studio/extraction"),
    (QSTermListResource, "/admin/quotes-studio/terms"),
    (QSTermReorderResource, "/admin/quotes-studio/terms/reorder"),
    (QSTermResource, "/admin/quotes-studio/terms/<int:term_id>"),
    (QSTermLinksResource, "/admin/quotes-studio/terms/<int:term_id>/links"),
    (QSTermActionResource, "/admin/quotes-studio/terms/<int:term_id>/<string:action>"),
    (QSDailyCalendarResource, "/admin/quotes-studio/daily"),
    (QSDailyEntryResource, "/admin/quotes-studio/daily/entry"),
    (QSDailyMoveResource, "/admin/quotes-studio/daily/move"),
    (QSDailyFillResource, "/admin/quotes-studio/daily/fill"),
    (QSDailySettingsResource, "/admin/quotes-studio/daily/settings"),
    (QSHomeConfigResource, "/admin/quotes-studio/home/<string:page>"),
    (QSExportResource, "/admin/quotes-studio/export/<string:what>"),
    (QSImageOptionsResource, "/admin/quotes-studio/images/options"),
    (QSImagePreviewResource, "/admin/quotes-studio/images/preview"),
    (QSImageTemplateListResource, "/admin/quotes-studio/images/templates"),
    (QSImageTemplateImportResource, "/admin/quotes-studio/images/templates/import"),
    (QSImageTemplateExportResource, "/admin/quotes-studio/images/templates/<string:ref>/export"),
    (QSImageTemplateResource, "/admin/quotes-studio/images/templates/<int:template_id>"),
    (
        QSImageTemplateActionResource,
        "/admin/quotes-studio/images/templates/<int:template_id>/<string:action>",
    ),
    (QSImageJobListResource, "/admin/quotes-studio/image-jobs"),
    (QSImageJobResource, "/admin/quotes-studio/image-jobs/<int:job_id>"),
    (QSImageJobZipResource, "/admin/quotes-studio/image-jobs/<int:job_id>/download.zip"),
    (
        QSImageJobItemFileResource,
        "/admin/quotes-studio/image-jobs/<int:job_id>/items/<int:item_id>/file",
    ),
    (QSImageJobActionResource, "/admin/quotes-studio/image-jobs/<int:job_id>/<string:action>"),
    (QSSocialDraftListResource, "/admin/quotes-studio/social-drafts"),
    (QSSocialDraftResource, "/admin/quotes-studio/social-drafts/<int:draft_id>"),
    (
        QSSocialDraftActionResource,
        "/admin/quotes-studio/social-drafts/<int:draft_id>/<string:action>",
    ),
]
