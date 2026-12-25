"""A signed-in customer's saved quotes and private boards.

Everything here is scoped to the customer of the request: there is no public endpoint
that lists anyone's saves or boards, and boards are private (no sharing). Only published
quotes can be saved; a saved quote that is later unpublished is hidden (not deleted) and
reappears if republished. Account deletion removes all of it (``erase``).
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, select

from ...extensions import db
from ...models import Customer, Quote, QuoteBoard, QuoteBoardItem, QuoteSave
from ...models.quotes import quote_term_links
from ...utils.errors import NotFoundError, ValidationError
from ...utils.validation import plain_text_problem
from ..serializers import iso
from . import text as qtext
from .library import AFFIRMATION_TYPES
from .public import card

MAX_SAVES = 2000
MAX_BOARDS = 50
MAX_BOARD_ITEMS = 500


def _published_quote(ref: Any) -> Quote:
    if not isinstance(ref, str) or not re.fullmatch(r"[a-z0-9-]{1,160}", ref):
        raise ValidationError("Choose a quote.")
    quote = db.session.scalar(
        select(Quote).where(
            (Quote.public_id == ref) | (Quote.slug == ref), Quote.status == "published"
        )
    )
    if quote is None:
        raise NotFoundError("Quote not found.")
    return quote


def saved(customer: Customer, args: dict[str, Any]) -> dict[str, Any]:
    stmt = (
        select(Quote, QuoteSave.created_at)
        .join(QuoteSave, QuoteSave.quote_id == Quote.id)
        .where(QuoteSave.customer_id == customer.id, Quote.status == "published")
    )
    kind = args.get("type")
    if kind == "affirmations":
        stmt = stmt.where(Quote.content_type.in_(AFFIRMATION_TYPES))
    elif kind == "quotes":
        stmt = stmt.where(~Quote.content_type.in_(AFFIRMATION_TYPES))
    if q := (args.get("q") or "").strip()[:100]:
        for word in qtext.normalise(q).split()[:6]:
            stmt = stmt.where(Quote.normalized_text.like(f"%{word}%"))
    if (term := args.get("category")) and str(term).isdigit():
        stmt = stmt.where(
            Quote.id.in_(
                select(quote_term_links.c.quote_id).where(quote_term_links.c.term_id == int(term))
            )
        )
    rows = db.session.execute(stmt.order_by(QuoteSave.created_at.desc()).limit(MAX_SAVES)).all()
    items = [{**card(q), "saved_at": iso(at)} for q, at in rows]
    categories: dict[int, dict[str, Any]] = {}
    for q, _at in rows:
        for t in q.terms:
            if t.status == "active":
                categories.setdefault(
                    t.id, {"id": t.id, "name": t.name, "kind": t.kind, "count": 0}
                )
                categories[t.id]["count"] += 1
    return {
        "items": items,
        "categories": sorted(categories.values(), key=lambda c: (-c["count"], c["name"])),
        "ids": saved_ids(customer),
    }


def saved_ids(customer: Customer) -> list[str]:
    return list(
        db.session.scalars(
            select(Quote.public_id)
            .join(QuoteSave, QuoteSave.quote_id == Quote.id)
            .where(QuoteSave.customer_id == customer.id)
        )
    )


def save(customer: Customer, ref: Any) -> bool:
    quote = _published_quote(ref)
    exists = db.session.scalar(
        select(QuoteSave.id).where(
            QuoteSave.customer_id == customer.id, QuoteSave.quote_id == quote.id
        )
    )
    if exists:
        return False
    count = db.session.scalar(select(func.count()).where(QuoteSave.customer_id == customer.id)) or 0
    if count >= MAX_SAVES:
        raise ValidationError(f"You can save up to {MAX_SAVES} quotes.")
    db.session.add(QuoteSave(customer_id=customer.id, quote_id=quote.id))
    from .events import record

    record("save", quote.id, 0)
    return True


def unsave(customer: Customer, ref: Any) -> None:
    if not isinstance(ref, str):
        raise ValidationError("Choose a quote.")
    quote_id = db.session.scalar(
        select(Quote.id).where((Quote.public_id == ref) | (Quote.slug == ref))
    )
    if quote_id:
        db.session.execute(
            QuoteSave.__table__.delete().where(
                QuoteSave.customer_id == customer.id, QuoteSave.quote_id == quote_id
            )
        )


def merge_guest(customer: Customer, refs: Any) -> int:
    """Add favourites kept on the device before signing in (published quotes only)."""
    if not isinstance(refs, list):
        raise ValidationError("Send a list of quote ids.")
    added = 0
    for ref in refs[:200]:
        try:
            added += 1 if save(customer, ref) else 0
        except (ValidationError, NotFoundError):
            continue
    return added


# ---- boards ---------------------------------------------------------------------------------


def _board(customer: Customer, board_id: int) -> QuoteBoard:
    board = db.session.get(QuoteBoard, board_id)
    if board is None or board.customer_id != customer.id:
        raise NotFoundError("Board not found.")  # never reveals other customers' boards
    return board


def _name(raw: Any) -> str:
    name = re.sub(r"\s+", " ", str(raw or "")).strip()
    if not name or len(name) > 80:
        raise ValidationError(details={"name": ["Between 1 and 80 characters."]})
    if problem := plain_text_problem(name):
        raise ValidationError(details={"name": [problem]})
    return name


def board_dict(board: QuoteBoard, with_items: bool = False) -> dict[str, Any]:
    visible = [i for i in board.items if i.quote and i.quote.status == "published"]
    data = {
        "id": board.id,
        "name": board.name,
        "count": len(visible),
        "updated_at": iso(board.updated_at),
        "preview": [i.quote.text[:140] for i in visible[:2]],
    }
    if with_items:
        data["items"] = [card(i.quote) for i in visible]
    return data


def boards(customer: Customer) -> list[dict[str, Any]]:
    return [
        board_dict(b)
        for b in db.session.scalars(
            select(QuoteBoard)
            .where(QuoteBoard.customer_id == customer.id)
            .order_by(QuoteBoard.name)
        )
    ]


def board_detail(customer: Customer, board_id: int) -> dict[str, Any]:
    return board_dict(_board(customer, board_id), with_items=True)


def create_board(customer: Customer, data: dict[str, Any]) -> QuoteBoard:
    count = (
        db.session.scalar(select(func.count()).where(QuoteBoard.customer_id == customer.id)) or 0
    )
    if count >= MAX_BOARDS:
        raise ValidationError(f"You can have up to {MAX_BOARDS} boards.")
    board = QuoteBoard(customer_id=customer.id, name=_name((data or {}).get("name")))
    db.session.add(board)
    db.session.flush()
    return board


def rename_board(customer: Customer, board_id: int, data: dict[str, Any]) -> QuoteBoard:
    board = _board(customer, board_id)
    board.name = _name((data or {}).get("name"))
    return board


def delete_board(customer: Customer, board_id: int) -> None:
    db.session.delete(_board(customer, board_id))


def add_to_board(customer: Customer, board_id: int, ref: Any) -> QuoteBoard:
    board = _board(customer, board_id)
    quote = _published_quote(ref)
    if any(i.quote_id == quote.id for i in board.items):
        return board
    if len(board.items) >= MAX_BOARD_ITEMS:
        raise ValidationError(f"A board holds up to {MAX_BOARD_ITEMS} quotes.")
    board.items.append(QuoteBoardItem(quote_id=quote.id, position=len(board.items)))
    db.session.flush()
    return board


def remove_from_board(customer: Customer, board_id: int, ref: Any) -> QuoteBoard:
    board = _board(customer, board_id)
    if not isinstance(ref, str):
        raise ValidationError("Choose a quote.")
    board.items = [
        i for i in board.items if not (i.quote and ref in (i.quote.public_id, i.quote.slug))
    ]
    return board


def erase(customer: Customer) -> None:
    """Account deletion: remove every save and board (no copies are kept)."""
    db.session.execute(QuoteSave.__table__.delete().where(QuoteSave.customer_id == customer.id))
    for board in db.session.scalars(
        select(QuoteBoard).where(QuoteBoard.customer_id == customer.id)
    ):
        db.session.delete(board)
    db.session.flush()
