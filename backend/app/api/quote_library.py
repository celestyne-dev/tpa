"""Public quote library API (published content only) and the customer's saved quotes.

Public (cacheable, prerendered):
  GET /quote-library/search · /suggest · /home/<page> · /terms/<kind> · /terms/<kind>/<slug>
      · /quotes/<slug> · /daily · /slugs
Customer (signed in; never public):
  /account/quotes/saved · /account/quotes/saved/<ref> · /account/quotes/saved/merge
  /account/quotes/boards · /account/quotes/boards/<id> · /account/quotes/boards/<id>/items
Anonymous interaction counter: POST /analytics/quote-event (always 204).
"""

from __future__ import annotations

from flask import current_app, request
from flask_restful import Resource

from ..auth.customer_session import current_customer, require_customer
from ..extensions import db, limiter
from ..services.quotes import daily, events, home, public, saves, terms
from ..utils.errors import NotFoundError, ValidationError
from ..utils.responses import success

TERM_KINDS = {"category": "category", "emotion": "emotion", "affirmation": "affirmation"}


def _args() -> dict:
    return {k: v[:160] for k, v in request.args.items()}


def _page() -> tuple[int, int]:
    try:
        return max(1, min(10000, int(request.args.get("page") or 1))), max(
            1, min(48, int(request.args.get("page_size") or 24))
        )
    except ValueError:
        raise ValidationError("page and page_size must be numbers.") from None


class QuoteSearchResource(Resource):
    decorators = [limiter.limit("120 per minute")]

    def get(self):
        items, meta = public.search(_args())
        return success(items, meta)


class QuoteSuggestResource(Resource):
    decorators = [limiter.limit("120 per minute")]

    def get(self):
        return success(public.suggestions(request.args.get("q", "")))


class QuoteHomeResource(Resource):
    def get(self, page: str):
        if page not in home.PAGES:
            raise NotFoundError("Unknown page.")
        return success(home.payload(page))


class QuoteTermListResource(Resource):
    def get(self, kind: str):
        if kind not in TERM_KINDS:
            raise NotFoundError("Unknown taxonomy.")
        return success(terms.public_terms(kind))


class QuoteTermResource(Resource):
    def get(self, kind: str, slug: str):
        if kind not in TERM_KINDS:
            raise NotFoundError("Unknown taxonomy.")
        page, size = _page()
        return success(public.term_page(kind, slug[:120], page, size))


class QuoteRecordResource(Resource):
    def get(self, slug: str):
        return success(public.quote_page(slug[:160]))


class DailyQuoteResource(Resource):
    def get(self):
        return success(daily.public_today())


class QuoteSlugsResource(Resource):
    """Published quote slugs, for prerendering share pages (public data only)."""

    def get(self):
        return success(public.all_slugs())


class QuoteEventResource(Resource):
    method_decorators = {
        "post": [limiter.limit(lambda: current_app.config["RATELIMIT_ANALYTICS_COLLECT"])]
    }

    def post(self):
        raw = request.get_data(cache=False, as_text=False)[: events.MAX_BODY + 1]
        result = events.collect(raw)
        if result.get("recorded"):
            db.session.commit()
        else:
            db.session.rollback()
        return "", 204, {"Cache-Control": "no-store"}


# ---- customer -----------------------------------------------------------------------------


def _json() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValidationError("Send a JSON object.")
    return data


class SavedQuotesResource(Resource):
    method_decorators = {"post": [limiter.limit("60 per minute")]}

    @require_customer
    def get(self):
        return success(saves.saved(current_customer(), _args()))

    @require_customer
    def post(self):
        created = saves.save(current_customer(), _json().get("quote"))
        db.session.commit()
        return success(
            {"saved": True, "created": created, "ids": saves.saved_ids(current_customer())}
        )


class SavedQuoteResource(Resource):
    @require_customer
    def delete(self, ref: str):
        saves.unsave(current_customer(), ref[:160])
        db.session.commit()
        return success({"saved": False, "ids": saves.saved_ids(current_customer())})


class SavedQuotesMergeResource(Resource):
    method_decorators = {"post": [limiter.limit("10 per minute")]}

    @require_customer
    def post(self):
        added = saves.merge_guest(current_customer(), _json().get("quotes"))
        db.session.commit()
        return success({"added": added, "ids": saves.saved_ids(current_customer())})


class BoardListResource(Resource):
    method_decorators = {"post": [limiter.limit("30 per minute")]}

    @require_customer
    def get(self):
        return success(saves.boards(current_customer()))

    @require_customer
    def post(self):
        board = saves.create_board(current_customer(), _json())
        db.session.commit()
        return success(saves.board_dict(board), status=201)


class BoardResource(Resource):
    @require_customer
    def get(self, board_id: int):
        return success(saves.board_detail(current_customer(), board_id))

    @require_customer
    def patch(self, board_id: int):
        board = saves.rename_board(current_customer(), board_id, _json())
        db.session.commit()
        return success(saves.board_dict(board))

    @require_customer
    def delete(self, board_id: int):
        saves.delete_board(current_customer(), board_id)
        db.session.commit()
        return success({"deleted": True})


class BoardItemsResource(Resource):
    method_decorators = {"post": [limiter.limit("60 per minute")]}

    @require_customer
    def post(self, board_id: int):
        board = saves.add_to_board(current_customer(), board_id, _json().get("quote"))
        db.session.commit()
        return success(saves.board_dict(board, with_items=True))

    @require_customer
    def delete(self, board_id: int):
        board = saves.remove_from_board(
            current_customer(), board_id, request.args.get("quote", "")[:160]
        )
        db.session.commit()
        return success(saves.board_dict(board, with_items=True))


PUBLIC_QUOTE_LIBRARY_ROUTES = [
    (QuoteSearchResource, "/quote-library/search"),
    (QuoteSuggestResource, "/quote-library/suggest"),
    (QuoteHomeResource, "/quote-library/home/<string:page>"),
    (QuoteTermListResource, "/quote-library/terms/<string:kind>"),
    (QuoteTermResource, "/quote-library/terms/<string:kind>/<string:slug>"),
    (QuoteRecordResource, "/quote-library/quotes/<string:slug>"),
    (DailyQuoteResource, "/quote-library/daily"),
    (QuoteSlugsResource, "/quote-library/slugs"),
    (QuoteEventResource, "/analytics/quote-event"),
    (SavedQuotesResource, "/account/quotes/saved"),
    (SavedQuotesMergeResource, "/account/quotes/saved/merge"),
    (SavedQuoteResource, "/account/quotes/saved/<string:ref>"),
    (BoardListResource, "/account/quotes/boards"),
    (BoardResource, "/account/quotes/boards/<int:board_id>"),
    (BoardItemsResource, "/account/quotes/boards/<int:board_id>/items"),
]
