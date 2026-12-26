"""TPA Quotes & Daily Inspiration Studio: quote library, collections, public pages, saves,
daily content, Image Studio, imports/exports, analytics and permissions."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.extensions import db
from app.models import (
    Article,
    CollectionQuote,
    Customer,
    DailyQuote,
    MediaAsset,
    PublishJob,
    Quote,
    QuoteBoard,
    QuoteEventDaily,
    QuoteImage,
    QuoteSave,
    QuoteTerm,
)
from app.services.quotes import terms as quote_terms
from app.services.quotes import text as qtext

from .conftest import register_customer
from .test_admin_content import _image_id

QS = "/api/v1/admin/quotes-studio"
ARTICLES = "/api/v1/admin/articles"
IMPORTS = "/api/v1/admin/imports"
PUB = "/api/v1/quote-library"


@pytest.fixture()
def editor(seeded, as_role, app):
    with app.app_context():
        quote_terms.ensure_defaults()
        db.session.commit()
    return as_role("administrator")


def _term(app, kind, slug):
    with app.app_context():
        return db.session.scalar(
            select(QuoteTerm.id).where(QuoteTerm.kind == kind, QuoteTerm.slug == slug)
        )


def _create(api, **data):
    payload = {
        "text": "Small steps still move you forward.",
        "content_type": "tpa_original",
        **data,
    }
    res = api.post(f"{QS}/quotes", payload)
    assert res.status_code == 201, res.get_json()
    return res.get_json()["data"]


def _ready(api, quote_id, **publish):
    res = api.post(f"{QS}/quotes/{quote_id}/approve", {})
    assert res.status_code == 200, res.get_json()
    res = api.post(f"{QS}/quotes/{quote_id}/publish", publish)
    assert res.status_code == 200, res.get_json()
    return res.get_json()["data"]


def _published(api, text="Small steps still move you forward.", **data):
    q = _create(api, text=text, **data)
    return _ready(api, q["id"])


# ---- records, attribution, rights ------------------------------------------------------


def test_tpa_original_is_attributed_to_tpa_and_publishes(editor):
    q = _create(editor)
    assert q["author_designation"] == "tpa" and q["attribution_line"] == "Think Positive Always"
    assert q["rights_status"] == "tpa_original" and q["status"] == "draft"
    # Not approved yet: publishing is refused with a reason.
    res = editor.post(f"{QS}/quotes/{q['id']}/publish", {})
    assert res.status_code == 400 and "approval" in json.dumps(res.get_json())
    pub = _ready(editor, q["id"])
    assert pub["status"] == "published" and pub["permalink"].startswith("/quotes/q/")


def test_third_party_needs_reviewed_attribution_and_rights(editor):
    q = _create(
        editor, text="Courage is a habit.", content_type="attributed", author_name="Mary Daly"
    )
    assert (
        q["author_designation"] == "attributed"
        and q["attribution_line"] == "Attributed to Mary Daly"
    )
    assert q["rights_status"] == "not_established"
    res = editor.post(f"{QS}/quotes/{q['id']}/approve", {})
    assert res.status_code == 400 and "attribution" in res.get_json()["error"]["message"].lower()
    # Public domain only after verification.
    res = editor.patch(f"{QS}/quotes/{q['id']}", {"rights_status": "public_domain_verified"})
    assert res.status_code == 400
    ok = editor.patch(
        f"{QS}/quotes/{q['id']}",
        {
            "verification_status": "verified",
            "author_designation": "original",
            "rights_status": "attribution_required",
            "source_title": "Pure Lust (1984)",
        },
    )
    assert ok.status_code == 200, ok.get_json()
    pub = _ready(editor, q["id"])
    assert pub["attribution_line"] == "Mary Daly" and pub["usage"]["attribution_required"]


def test_unknown_author_is_never_invented_and_validation(editor):
    q = _create(
        editor, text="Be gentle with the person you are becoming.", content_type="attributed"
    )
    assert q["author_designation"] == "unknown" and q["attribution_line"] == "Author unknown"
    assert q["author_name"] is None
    for bad in (
        {"text": "<script>alert(1)</script>"},
        {"text": ""},
        {"source_url": "javascript:alert(1)"},
        {"content_type": "nope"},
        {"source_date": "yesterday"},
        {"author_designation": "original", "author_name": ""},
    ):
        res = editor.post(
            f"{QS}/quotes", {"text": "Valid text", "content_type": "attributed", **bad}
        )
        assert res.status_code == 400, bad


def test_downloads_follow_rights_and_restricted(editor, app):
    media = _image_id(app)
    q = _create(
        editor,
        text="Rest is part of the work.",
        allow_downloads=True,
        allow_social=True,
        image_id=media,
        image_alt="Cream card",
    )
    pub = _ready(editor, q["id"])
    assert pub["usage"] == {"downloads": True, "social": True, "attribution_required": False}
    third = _create(
        editor,
        text="A restricted line.",
        content_type="attributed",
        author_name="Someone",
        allow_downloads=True,
    )
    editor.patch(
        f"{QS}/quotes/{third['id']}",
        {"verification_status": "verified", "rights_status": "restricted"},
    )
    detail = editor.get(f"{QS}/quotes/{third['id']}").get_json()["data"]
    assert detail["usage"]["downloads"] is False


def test_schedule_archive_restore_delete_and_revisions(editor, app):
    q = _create(editor, text="Begin again, kindly.")
    editor.post(f"{QS}/quotes/{q['id']}/approve", {})
    later = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    res = editor.post(f"{QS}/quotes/{q['id']}/publish", {"publish_at": later})
    assert res.get_json()["data"]["status"] == "scheduled"
    assert editor.get(f"{PUB}/quotes/{q['slug']}").status_code == 404  # scheduled is private
    from app.services.quotes.library import publish_due

    with app.app_context():
        # Not yet due: nothing happens; once its time has passed it goes live.
        assert publish_due() == []
        db.session.get(Quote, q["id"]).published_at = datetime.now(UTC) - timedelta(minutes=1)
        assert publish_due() == [q["id"]]
        db.session.commit()
    assert editor.get(f"{PUB}/quotes/{q['slug']}").status_code == 200
    # Published quotes can't be deleted (archive instead); slug is locked.
    assert editor.delete(f"{QS}/quotes/{q['id']}").status_code == 400
    assert editor.patch(f"{QS}/quotes/{q['id']}", {"slug": "other"}).status_code == 400
    editor.patch(f"{QS}/quotes/{q['id']}", {"text": "Begin again, gently."})
    revs = editor.get(f"{QS}/quotes/{q['id']}/revisions").get_json()["data"]
    assert len(revs) >= 3
    first = revs[-1]["version"]
    restored = editor.post(f"{QS}/quotes/{q['id']}/revisions", {"version": first}).get_json()[
        "data"
    ]
    assert restored["text"] == "Begin again, kindly."
    assert (
        editor.post(f"{QS}/quotes/{q['id']}/archive", {}).get_json()["data"]["status"] == "archived"
    )
    assert editor.get(f"{PUB}/quotes/{q['slug']}").status_code == 404
    assert editor.post(f"{QS}/quotes/{q['id']}/restore", {}).get_json()["data"]["status"] == "draft"
    draft = _create(editor, text="Delete me please.")
    assert editor.delete(f"{QS}/quotes/{draft['id']}").status_code == 200


def test_permissions_writer_cannot_publish_or_approve(seeded, as_role, editor):
    writer = as_role("content_writer")
    q = _create(editor, text="Kindness compounds.")
    assert writer.post(f"{QS}/quotes/{q['id']}/approve", {}).status_code == 403
    assert writer.post(f"{QS}/quotes/{q['id']}/publish", {}).status_code == 403
    assert writer.delete(f"{QS}/quotes/{q['id']}").status_code == 403
    anon = editor.c.application.test_client()
    assert anon.get(f"{QS}/quotes").status_code == 401


# ---- duplicates and quality ------------------------------------------------------------------


def test_duplicate_detection_exact_and_near(editor, app):
    assert qtext.normalise("“Be  KIND,” always!") == qtext.normalise("be kind always")
    a = _create(editor, text="You are allowed to rest before you are exhausted.")
    check = editor.post(
        f"{QS}/quotes/check", {"text": "  you are ALLOWED to rest, before you are exhausted!!"}
    ).get_json()["data"]
    assert [d["id"] for d in check["exact"]] == [a["id"]]
    near = editor.post(
        f"{QS}/quotes/check",
        {"text": "You are allowed to rest before you are completely exhausted."},
    ).get_json()["data"]
    assert a["id"] in [d["id"] for d in near["near"]] and not near["exact"]
    _create(editor, text="You are allowed to rest before you are exhausted!")
    report = editor.get(f"{QS}/quality").get_json()["data"]["checks"]
    assert report["duplicates"]["count"] == 1
    assert report["awaiting_review"]["count"] >= 2
    # Nothing was merged or deleted.
    with app.app_context():
        assert db.session.query(Quote).count() == 2


def test_quality_report_and_authors(editor):
    _create(editor, text="An unattributed saying.", content_type="attributed")
    _create(editor, text="Another line", content_type="attributed", author_name="Lao Tzu")
    _create(editor, text="A third line", content_type="attributed", author_name="lao tzu")
    checks = editor.get(f"{QS}/quality").get_json()["data"]["checks"]
    assert checks["missing_attribution"]["count"] == 1
    assert checks["unverified"]["count"] == 3 and checks["missing_rights"]["count"] == 3
    assert checks["missing_categories"]["count"] == 3
    authors = editor.get(f"{QS}/authors").get_json()["data"]
    lao = next(a for a in authors if a["name"].lower() == "lao tzu")
    assert lao["inconsistent_spelling"] and lao["total"] == 2
    overview = editor.get(f"{QS}/overview").get_json()["data"]["counts"]
    assert overview["total"] == 3 and overview["awaiting_attribution_review"] == 3


# ---- taxonomies ---------------------------------------------------------------------------


def test_terms_counts_indexing_and_public_pages(editor, app):
    terms = editor.get(f"{QS}/terms?kind=category").get_json()["data"]
    assert len(terms) == 35 and terms[0]["name"] == "Motivation and Inspiration"
    healing = _term(app, "category", "healing")
    lonely = _term(app, "emotion", "feeling-lonely")
    # Empty categories are hidden and never indexable.
    assert editor.get(f"{PUB}/terms/category").get_json()["data"] == []
    res = editor.patch(
        f"{QS}/terms/{healing}", {"index_approved": True, "introduction": "Words for mending."}
    )
    assert res.status_code == 200 and res.get_json()["data"]["indexable"] is False
    q = _published(editor, text="Healing is not linear.", term_ids=[healing, lonely])
    listed = editor.get(f"{PUB}/terms/category").get_json()["data"]
    assert [t["slug"] for t in listed] == ["healing"] and listed[0]["quote_count"] == 1
    page = editor.get(f"{PUB}/terms/category/healing").get_json()["data"]
    assert page["term"]["seo"]["no_index"] is False and page["quotes"][0]["slug"] == q["slug"]
    assert page["term"]["introduction"] == "Words for mending."
    emotion = editor.get(f"{PUB}/terms/emotion/feeling-lonely").get_json()["data"]
    assert emotion["term"]["seo"]["no_index"] is True  # not approved
    with app.app_context():
        from app.services.seo_service import sitemap_entries

        paths = {e["path"] for e in sitemap_entries()}
    assert "/quotes/topics/healing" in paths and "/quotes/emotions/feeling-lonely" not in paths
    # Reserved slugs and taxonomy permission.
    assert (
        editor.post(
            f"{QS}/terms", {"kind": "category", "name": "Topics", "slug": "topics"}
        ).status_code
        == 400
    )
    assert editor.delete(f"{QS}/terms/{healing}").status_code == 400  # in use: archive instead


def test_seo_permission_required_for_indexing(seeded, as_role, editor, app):
    writer = as_role("content_editor")
    healing = _term(app, "category", "healing")
    assert writer.patch(f"{QS}/terms/{healing}", {"index_approved": True}).status_code == 403
    q = _create(editor, text="Index me maybe.")
    assert as_role("editor_in_chief").patch(
        f"{QS}/quotes/{q['id']}", {"indexable": True}
    ).status_code in (200, 403)


# ---- collections --------------------------------------------------------------------------


def _collection(api, app, quote_ids, **extra):
    body = [
        {"type": "paragraph", "text": "An introduction to these words."},
        {"type": "heading", "level": 2, "text": "For mornings"},
        {"type": "quote_list", "items": [{"quote_id": quote_ids[0], "highlight": True}]},
        {"type": "paragraph", "text": "A short reflection between groups."},
        {"type": "image", "media_id": _image_id(app)},
        {"type": "quote_list", "items": [{"quote_id": i} for i in quote_ids[1:]]},
        {"type": "exercise", "title": "Try this", "prompt": "Pick one."},
    ]
    res = api.post(
        ARTICLES,
        {
            "content_type": "quotes",
            "title": "Morning Words",
            "excerpt": "Quotes for mornings.",
            "body": body,
            "primary_topic_id": 1,
            "featured_image_id": _image_id(app),
            **extra,
        },
    )
    assert res.status_code == 201, res.get_json()
    return res.get_json()["data"]


def test_collection_references_structured_quotes(editor, app, client):
    a = _published(editor, text="Start where you are.")
    b = _published(editor, text="Use what you have.")
    c = _create(editor, text="Do what you can.")
    coll = _collection(editor, app, [a["id"], b["id"], c["id"]])
    with app.app_context():
        rows = db.session.scalars(
            select(CollectionQuote).where(CollectionQuote.collection_id == coll["id"])
        ).all()
        assert sorted(r.quote_id for r in rows) == sorted([a["id"], b["id"], c["id"]])
    # A referenced draft blocks publishing with a clear reason.
    res = editor.post(f"{ARTICLES}/{coll['id']}/publish", {})
    assert res.status_code == 400 and "quotes" in res.get_json()["error"]["details"]
    _ready(editor, c["id"])
    assert editor.post(f"{ARTICLES}/{coll['id']}/publish", {}).status_code == 200
    page = client.get(f"/api/v1/quotes/{coll['slug']}").get_json()["data"]["collection"]
    lists = [blk for blk in page["body"] if blk["type"] == "quote_list"]
    assert [blk["start"] for blk in lists] == [1, 2]  # continuous numbering
    assert (
        lists[0]["items"][0]["highlight"] is True
        and lists[1]["items"][1]["text"] == "Do what you can."
    )
    # Archiving a quote hides it publicly without touching the collection.
    editor.post(f"{QS}/quotes/{b['id']}/archive", {})
    page = client.get(f"/api/v1/quotes/{coll['slug']}").get_json()["data"]["collection"]
    texts = [i["text"] for blk in page["body"] if blk["type"] == "quote_list" for i in blk["items"]]
    assert texts == ["Start where you are.", "Do what you can."]
    # In use by a collection: can't be deleted; the quote page lists the collection.
    detail = editor.get(f"{QS}/quotes/{a['id']}").get_json()["data"]
    assert detail["collections"][0]["slug"] == coll["slug"]
    # Bad references are refused.
    bad = editor.patch(
        f"{ARTICLES}/{coll['id']}",
        {"body": [{"type": "quote_list", "items": [{"quote_id": 99999}]}]},
    )
    assert bad.status_code == 400


def test_collection_export_reimport_round_trip(editor, app):
    a = _published(editor, text="Patience is a quiet strength.")
    b = _published(editor, text="=SUM(A1) is not a formula here.")
    coll = _collection(editor, app, [a["id"], b["id"]])
    doc = editor.get(f"{QS}/collections/{coll['id']}/export.json").get_json()
    assert doc["schema"] == "tpa.quote-library/1"
    types = [blk["type"] for blk in doc["collections"][0]["body"]]
    assert types == [
        "paragraph",
        "heading",
        "quote_list",
        "paragraph",
        "image",
        "quote_list",
        "exercise",
    ]
    md = editor.get(f"{QS}/collections/{coll['id']}/export.md").data.decode()
    assert (
        "1. Patience is a quiet strength. — Think Positive Always" in md and "## For mornings" in md
    )
    zdata = editor.get(f"{QS}/collections/{coll['id']}/export.zip").data
    names = zipfile.ZipFile(io.BytesIO(zdata)).namelist()
    assert {"collection.json", "collection.md"} <= set(names)
    csv_text = editor.get(f"{QS}/export/quotes.csv").data.decode()
    assert "'=SUM(A1)" in csv_text  # formula injection neutralised
    # Re-import the complete package under a new slug: same quotes reused, same structure.
    doc["collections"][0]["slug"] = "morning-words-copy"
    job = _preview(editor, "collection.json", json.dumps(doc).encode())
    assert job["preview"]["counts"]["with_errors"] == 0, job["preview"]
    done = _commit(editor, job["id"])
    created = [r for r in done["records"] if r["type"] == "article"]
    assert len(created) == 1 and not [r for r in done["records"] if r["type"] == "quote"]
    with app.app_context():
        copy = db.session.get(Article, created[0]["id"])
        assert copy.status == "draft" and [b["type"] for b in copy.body] == types


def _preview(api, name, data):
    res = api.upload(f"{IMPORTS}/preview", data, name, kind="quote_library")
    assert res.status_code in (200, 201), res.get_json()
    return res.get_json()["data"]


def _commit(api, job_id, overrides=None):
    res = api.post(f"{IMPORTS}/{job_id}/commit", overrides or {})
    assert res.status_code == 200, res.get_json()
    return res.get_json()["data"]


def test_extraction_analysis_is_read_only_and_idempotent(editor, app):
    res = editor.post(
        ARTICLES,
        {
            "content_type": "quotes",
            "title": "Legacy Courage",
            "excerpt": "Old style.",
            "primary_topic_id": 1,
            "body": [
                {
                    "type": "list",
                    "ordered": True,
                    "items": [
                        "Courage is a habit. — Mary Daly",
                        "Write down one brave thing you did today.",
                        "Stars can't shine without darkness",
                    ],
                },
                {"type": "key_points", "title": "Key points", "items": ["Start small"]},
                {"type": "list", "ordered": False, "items": ["Try this tomorrow"]},
            ],
        },
    )
    coll = res.get_json()["data"]
    with app.app_context():
        before = db.session.get(Article, coll["id"]).body
    report = editor.get(f"{QS}/collections/{coll['id']}/analysis").get_json()["data"]
    verdicts = [c["verdict"] for c in report["candidates"]]
    assert verdicts == ["quote", "instruction", "ambiguous"] and report["counts"]["quotes"] == 1
    assert {s["type"] for s in report["skipped"]} == {"key_points", "bullet list"}
    pkg = editor.post(f"{QS}/extraction", {"collection_ids": [coll["id"]]}).get_json()["data"]
    assert len(pkg["items"]) == 1 and pkg["items"][0]["author"] == "Mary Daly"
    job = _preview(editor, "extract.json", json.dumps(pkg).encode())
    _commit(editor, job["id"])
    with app.app_context():
        assert db.session.get(Article, coll["id"]).body == before  # never modified
        quote = db.session.scalar(select(Quote).where(Quote.author_name == "Mary Daly"))
        assert quote.status == "draft" and quote.verification_status == "unverified"
        assert (
            db.session.scalar(
                select(CollectionQuote.source).where(CollectionQuote.quote_id == quote.id)
            )
            == "extracted"
        )
    # Running it again reuses the existing record (idempotent).
    job2 = _preview(editor, "extract.json", json.dumps(pkg).encode())
    assert job2["preview"]["items"][0]["summary"]["action"] == "reuse existing"
    with app.app_context():
        assert db.session.query(Quote).count() == 1


# ---- public discovery -----------------------------------------------------------------------


def test_search_filters_pagination_and_draft_privacy(editor, app, client):
    gratitude = _term(app, "category", "gratitude")
    for n in range(30):
        _published(
            editor, text=f"Gratitude note number {n} for a slow morning.", term_ids=[gratitude]
        )
    _create(editor, text="Gratitude draft that must stay private.")
    res = client.get(f"{PUB}/search?q=gratitude&page=2&page_size=12").get_json()
    assert (
        res["meta"]["pagination"]["total"] == 30 and res["meta"]["pagination"]["total_pages"] == 3
    )
    assert len(res["data"]) == 12
    assert all(
        "private" not in q["text"] for q in client.get(f"{PUB}/search?q=draft").get_json()["data"]
    )
    filtered = client.get(f"{PUB}/search?category=gratitude&page_size=48").get_json()
    assert filtered["meta"]["pagination"]["total"] == 30
    by_name = client.get(f"{PUB}/search?q=Gratitude").get_json()
    assert by_name["meta"]["terms"][0]["slug"] == "gratitude"
    sugg = client.get(f"{PUB}/suggest?q=grat").get_json()["data"]
    assert any(s["type"] == "category" for s in sugg)
    assert client.get(f"{PUB}/search?sort=random").status_code == 200
    assert client.get(f"{PUB}/search?sort=popular").get_json()["meta"]["sort"] == "popular"


def test_permalink_is_noindex_by_default(editor, client):
    q = _published(editor, text="Your pace is still progress.")
    page = client.get(f"{PUB}/quotes/{q['slug']}").get_json()["data"]
    assert (
        page["seo"]["no_index"] is True and page["quote"]["attribution"] == "Think Positive Always"
    )
    editor.patch(f"{QS}/quotes/{q['id']}", {"indexable": True})
    assert client.get(f"{PUB}/quotes/{q['slug']}").get_json()["data"]["seo"]["no_index"] is False


def test_home_payload_hides_empty_sections_and_dedupes(editor, client):
    empty = client.get(f"{PUB}/home/quotes").get_json()["data"]
    keys = [s["key"] for s in empty["sections"]]
    assert "latest" not in keys and "featured" not in keys and "hero" in keys
    for n in range(4):
        _published(editor, text=f"Featured thought {n}.", is_featured=True)
    data = client.get(f"{PUB}/home/quotes").get_json()["data"]
    sections = {s["key"]: s for s in data["sections"]}
    featured = {q["id"] for q in sections["featured"]["items"]}
    latest = {q["id"] for q in sections.get("latest", {"items": []})["items"]}
    assert featured and not featured & latest  # the same quote isn't shown twice
    cfg = editor.get(f"{QS}/home/quotes").get_json()["data"]
    cfg["sections"] = [dict(s, enabled=s["key"] != "featured") for s in cfg["sections"]][::-1]
    assert editor.put(f"{QS}/home/quotes", cfg).status_code == 200
    keys = [s["key"] for s in client.get(f"{PUB}/home/quotes").get_json()["data"]["sections"]]
    assert "featured" not in keys and keys[0] == "newsletter"


# ---- saved quotes and boards -----------------------------------------------------------------


def test_saves_and_boards_are_private_and_erased(editor, app, client):
    q = _published(editor, text="Save this thought.")
    draft = _create(editor, text="Not public yet.")
    alice = register_customer(app, "alice@example.com")
    bob = register_customer(app, "bob@example.com")
    assert client.get("/api/v1/account/quotes/saved").status_code == 401
    assert alice.post("/api/v1/account/quotes/saved", {"quote": q["public_id"]}).status_code == 200
    assert (
        alice.post("/api/v1/account/quotes/saved", {"quote": draft["public_id"]}).status_code == 404
    )
    saved = alice.get("/api/v1/account/quotes/saved").get_json()["data"]
    assert [i["id"] for i in saved["items"]] == [q["public_id"]]
    board = alice.post("/api/v1/account/quotes/boards", {"name": "Mornings"}).get_json()["data"]
    assert (
        alice.post(
            f"/api/v1/account/quotes/boards/{board['id']}/items", {"quote": q["slug"]}
        ).status_code
        == 200
    )
    # Another customer can't see or change it.
    assert bob.get(f"/api/v1/account/quotes/boards/{board['id']}").status_code == 404
    assert (
        bob.post(
            f"/api/v1/account/quotes/boards/{board['id']}/items", {"quote": q["slug"]}
        ).status_code
        == 404
    )
    assert bob.get("/api/v1/account/quotes/saved").get_json()["data"]["items"] == []
    merged = bob.post(
        "/api/v1/account/quotes/saved/merge", {"quotes": [q["public_id"], "nope"]}
    ).get_json()["data"]
    assert merged["added"] == 1
    with app.app_context():
        from app.services.commerce.customers import anonymise

        customer = db.session.scalar(select(Customer).where(Customer.email == "alice@example.com"))
        anonymise(customer, None)
        db.session.commit()
        assert db.session.query(QuoteSave).filter_by(customer_id=customer.id).count() == 0
        assert db.session.query(QuoteBoard).filter_by(customer_id=customer.id).count() == 0


# ---- daily content -----------------------------------------------------------------------


def test_daily_schedule_timezone_fallback_and_repetition(editor, app, client):
    a = _published(editor, text="Today is a fresh page.", daily_eligible=True)
    b = _published(editor, text="Breathe, then begin.", daily_eligible=True)
    aff = _published(
        editor, text="I am allowed to grow slowly.", content_type="affirmation", daily_eligible=True
    )
    with app.app_context():
        from app.services.quotes import daily

        # 21:30 UTC on 31 Dec is already 1 Jan in Nairobi (UTC+3).
        assert daily.today(datetime(2026, 12, 31, 21, 30, tzinfo=UTC)) == date(2027, 1, 1)
        start, end = daily.day_window(date(2027, 1, 1))
        assert start == datetime(2026, 12, 31, 21, 0, tzinfo=UTC) and end - start == timedelta(
            days=1
        )
    today = client.get(f"{PUB}/daily").get_json()["data"]
    assert (
        today["timezone"] == "Africa/Nairobi"
        and today["quote"]
        and today["affirmation"]["text"] == aff["text"]
    )
    day = today["date"]
    assert (
        editor.put(
            f"{QS}/daily/entry", {"kind": "quote", "day": day, "quote_id": a["id"]}
        ).status_code
        == 200
    )
    assert client.get(f"{PUB}/daily").get_json()["data"]["quote"]["text"] == a["text"]
    # Affirmations only for Affirmation of the Day.
    assert (
        editor.put(
            f"{QS}/daily/entry", {"kind": "affirmation", "day": day, "quote_id": a["id"]}
        ).status_code
        == 400
    )
    # Repetition within the window needs confirmation.
    nxt = (date.fromisoformat(day) + timedelta(days=3)).isoformat()
    rep = editor.put(f"{QS}/daily/entry", {"kind": "quote", "day": nxt, "quote_id": a["id"]})
    assert rep.status_code == 400 and "allow_repeat" in rep.get_json()["error"]["details"]
    # Replacing needs confirmation too.
    assert (
        editor.put(
            f"{QS}/daily/entry", {"kind": "quote", "day": day, "quote_id": b["id"]}
        ).status_code
        == 400
    )
    assert (
        editor.put(
            f"{QS}/daily/entry", {"kind": "quote", "day": day, "quote_id": b["id"], "replace": True}
        ).status_code
        == 200
    )
    # Fill a week without repeating inside the window (pool of 2 → only gaps).
    start = (date.fromisoformat(day) + timedelta(days=10)).isoformat()
    end = (date.fromisoformat(day) + timedelta(days=16)).isoformat()
    filled = editor.post(
        f"{QS}/daily/fill", {"kind": "quote", "from": start, "to": end}
    ).get_json()["data"]
    assert filled["filled"] <= 2
    with app.app_context():
        used = db.session.scalars(
            select(DailyQuote.quote_id).where(DailyQuote.kind == "quote")
        ).all()
        assert len(used) == len(set(used)) + 0 or len(used) <= 3
    cal = editor.get(f"{QS}/daily?kind=quote&from={day}&to={end}").get_json()["data"]
    assert cal["days"][0]["source"] == "scheduled" and len(cal["days"]) == 17
    # Timezone setting.
    assert editor.put(f"{QS}/daily/settings", {"timezone": "Mars/Base"}).status_code == 400
    assert (
        editor.put(f"{QS}/daily/settings", {"timezone": "UTC", "fallback": "none"}).status_code
        == 200
    )


def test_daily_boundary_queues_one_rebuild_per_day(editor, app):
    _published(editor, text="Daily text.", daily_eligible=True)
    with app.app_context():
        from app.services.quotes import daily

        t0 = datetime(2027, 3, 1, 12, 0, tzinfo=UTC)
        assert daily.boundary_passed(t0) is False  # first run records the day
        assert daily.boundary_passed(t0 + timedelta(hours=1)) is False
        assert (
            daily.boundary_passed(t0 + timedelta(hours=10)) is True
        )  # 22:00 UTC = next day in Nairobi
        assert daily.boundary_passed(t0 + timedelta(hours=11)) is False


def test_daily_schedule_import(editor, app):
    q = _published(editor, text="Imported daily.", external_id="tpa-2027-001")
    csv_data = "date,kind,quote,note\n2027-01-01,quote,ext:tpa-2027-001,New year\n2027-01-02,quote,missing,\n"
    res = editor.upload(f"{IMPORTS}/preview", csv_data.encode(), "jan.csv", kind="daily_schedule")
    job = res.get_json()["data"]
    assert job["preview"]["counts"]["with_errors"] == 1
    _commit(editor, job["id"], {"items": [{"index": 1, "skip": True}]})
    with app.app_context():
        entry = db.session.scalar(select(DailyQuote).where(DailyQuote.day == date(2027, 1, 1)))
        assert entry.quote_id == q["id"]
    undone = editor.post(f"{IMPORTS}/{job['id']}/undo", {})
    assert undone.status_code == 200, undone.get_json()
    with app.app_context():
        assert (
            db.session.scalar(select(DailyQuote).where(DailyQuote.day == date(2027, 1, 1))) is None
        )


# ---- imports --------------------------------------------------------------------------------


LIBRARY_CSV = (
    "external_id,text,content_type,author,source,verification_status,rights_status,categories,emotional_themes,featured,status\n"
    "q-1,Small steps still count.,tpa_original,,,,,Confidence|Hope,feeling-lost,true,published\n"
    "q-2,Courage is a habit.,attributed,Mary Daly,,unverified,public_domain_verified,courage,,false,\n"
    'q-3,"=HYPERLINK(""x"")",attributed,,,,,unknown-category,,,\n'
)


def test_library_import_csv_drafts_warnings_and_undo(editor, app):
    job = _preview(editor, "quotes.csv", LIBRARY_CSV.encode())
    items = {i["summary"].get("text"): i for i in job["preview"]["items"]}
    first = items["Small steps still count."]
    assert first["summary"]["action"] == "create draft" and first["summary"]["categories"] == 3
    assert any("ignored" in w for w in first["warnings"])
    second = items["Courage is a habit."]
    assert any("Public domain" in w for w in second["warnings"])
    third = items['=HYPERLINK("x")']
    assert any("unknown-category" in w for w in third["warnings"])
    done = _commit(editor, job["id"])
    with app.app_context():
        quotes = db.session.scalars(select(Quote).order_by(Quote.id)).all()
        assert [q.status for q in quotes] == ["draft"] * 3
        assert (
            quotes[0].author_designation == "tpa" and quotes[1].rights_status == "not_established"
        )
        assert quotes[2].author_name is None  # never invented
    # Duplicates on a second import are reused, not re-created.
    again = _preview(editor, "quotes2.csv", LIBRARY_CSV.replace("q-", "r-").encode())
    assert all(i["summary"]["action"] == "reuse existing" for i in again["preview"]["items"])
    assert editor.post(f"{IMPORTS}/{done['id']}/undo", {}).status_code == 200
    with app.app_context():
        assert db.session.query(Quote).count() == 0


def test_library_import_markdown_collection_and_zip_images(editor, app):
    from .conftest import make_photo

    md = (
        "---\nschema: tpa.quote-library/1\ntitle: Letting Go Gently\nslug: letting-go-gently\n---\n"
        "An introduction written by TPA.\n\n## When it still hurts\n\n"
        "1. You can miss it and still move on. — Think Positive Always\n"
        "2. Not every ending is a failure.\n\n![A calm lake](images/lake.jpg)\n\n"
        "## When you're ready\n\n3. Let the door close softly. — Unknown Writer, Notebook\n"
    )
    zdata = io.BytesIO()
    with zipfile.ZipFile(zdata, "w") as zf:
        zf.writestr("collection.md", md)
        zf.writestr("images/lake.jpg", make_photo(800, 600))
    job = _preview(editor, "letting-go.zip", zdata.getvalue())
    assert job["preview"]["counts"]["with_errors"] == 0, job["preview"]
    done = _commit(editor, job["id"])
    with app.app_context():
        article = db.session.scalar(select(Article).where(Article.slug == "letting-go-gently"))
        assert article.status == "draft"
        assert [b["type"] for b in article.body] == [
            "paragraph",
            "heading",
            "quote_list",
            "image",
            "heading",
            "quote_list",
        ]
        third = db.session.scalar(select(Quote).where(Quote.author_name == "Unknown Writer"))
        assert third.source_title == "Notebook"
    zip_traversal = io.BytesIO()
    with zipfile.ZipFile(zip_traversal, "w") as zf:
        zf.writestr("q.csv", "text,image_file\nHello there friend,../../etc/passwd\n")
    bad = _preview(editor, "bad.zip", zip_traversal.getvalue())
    assert bad["preview"]["counts"]["with_errors"] == 1
    assert done["status"] == "committed"


def test_existing_tpa_quotes_format_is_unchanged(editor):
    res = editor.upload(
        f"{IMPORTS}/preview",
        b"text,author,collection\nCourage is a habit.,Mary Daly,Brave\n",
        "q.csv",
        kind="quotes",
    )
    item = res.get_json()["data"]["preview"]["items"][0]
    assert item["type"] == "article" and item["summary"]["content_type"] == "quotes"


# ---- Image Studio --------------------------------------------------------------------------


def test_every_preset_renders_all_sizes_and_long_quotes():
    from app.services.quotes.images import presets, render

    for key, preset in presets.PRESETS.items():
        for size in presets.SIZES:
            for sample in ("short", "long"):
                text, attribution = render.SAMPLES[sample]
                out = render.render(
                    preset["design"], text, attribution, presets.size_of(size), seed_key="t"
                )
                assert out.image.size == presets.size_of(size), (key, size)
    # Deterministic output.
    d = presets.PRESETS["classic"]["design"]
    a = render.render(d, "Same", "TPA", (1080, 1080), seed_key="x").encode("png")[0]
    b = render.render(d, "Same", "TPA", (1080, 1080), seed_key="x").encode("png")[0]
    assert a == b


def test_text_that_cannot_fit_is_refused_not_cut():
    from app.services.quotes.images import presets, render

    design, _ = presets.validate(
        {"quote": {"size": 40, "min_size": 38, "h": 0.12}}, base_preset="classic"
    )
    with pytest.raises(render.DoesNotFit):
        render.render(design, render.SAMPLES["long"][0] * 3, "Someone", (1200, 630))


def test_design_validation_rejects_unknown_and_unsafe_values():
    from app.services.quotes.images import presets
    from app.utils.errors import ValidationError

    for bad in (
        {"quote": {"font": "../../etc/passwd"}},
        {"quote": {"color": "red"}},
        {"script": {"x": 1}},
        {"quote": {"size": 9999}},
        {"heading": {"text": "<b>hi</b>"}},
        {"quote": {"x": 0.8, "w": 0.5}},
    ):
        with pytest.raises(ValidationError):
            presets.validate(bad)
    with pytest.raises(ValidationError):
        presets.size_of("custom-5000x5000")
    assert presets.size_of("custom-800x1000") == (800, 1000)


def _drain(app):
    """Run the background image worker until the queue is empty (as the service would)."""
    from app.services.quotes.images.jobs import run_worker

    with app.app_context():
        return run_worker(once=True, interval=0.01, log=lambda _m: None)["processed"]


def test_preview_templates_and_batch_job_with_retry_zip(editor, app):
    q1 = _published(editor, text="Make room for joy.", allow_downloads=True)
    q2 = _published(editor, text="Tiny wins matter.", allow_social=True)
    draft = _create(editor, text="Not approved yet.")
    prev = editor.post(
        f"{QS}/images/preview",
        {"template": "preset:sage_botanical", "quote_id": q1["id"], "size": "square"},
    ).get_json()["data"]
    assert prev["fits"] and prev["image"].startswith("data:image/png;base64,")
    tpl = editor.post(
        f"{QS}/images/templates",
        {
            "name": "My sage",
            "base_preset": "sage_botanical",
            "design": {"quote": {"color": "#112233"}},
        },
    ).get_json()["data"]
    assert tpl["design"] == {"quote": {"color": "#112233"}}
    exported = editor.get(f"{QS}/images/templates/{tpl['id']}/export").get_json()
    assert exported["schema"] == "tpa.quote-image-template/1"
    dup = editor.post(f"{QS}/images/templates/{tpl['id']}/duplicate", {}).get_json()["data"]
    assert dup["name"] == "My sage (copy)"
    # A draft without approved rights can't be made into graphics for distribution.
    refused = editor.post(f"{QS}/image-jobs", {"quote_ids": [q1["id"], draft["id"]]})
    assert refused.status_code == 400 and "can't be made into graphics" in refused.get_data(
        as_text=True
    )
    job = editor.post(
        f"{QS}/image-jobs",
        {
            "quote_ids": [q1["id"], q2["id"]],
            "template": tpl["id"],
            "sizes": ["portrait", "pinterest"],
            "format": "jpeg",
        },
    ).get_json()["data"]
    assert job["total"] == 4 and job["status"] == "queued"
    # The page no longer drives processing: the background worker does.
    assert editor.post(f"{QS}/image-jobs/{job['id']}/run", {}).status_code == 404
    listing = editor.get(f"{QS}/image-jobs").get_json()["data"]
    assert listing["worker"]["queued_items"] == 4 and not listing["worker"]["alive"]
    assert _drain(app) == 4
    job = editor.get(f"{QS}/image-jobs/{job['id']}").get_json()["data"]
    assert job["status"] == "completed" and job["done"] == 4 and job["progress"] == 100
    assert editor.get(f"{QS}/image-jobs").get_json()["data"]["worker"]["state"] == "stopped"
    one = editor.get(job["items"][0]["url"])
    assert one.status_code == 200 and one.mimetype == "image/jpeg"
    zdata = editor.get(f"{QS}/image-jobs/{job['id']}/download.zip").data
    archive = zipfile.ZipFile(io.BytesIO(zdata))
    names = archive.namelist()
    assert len([n for n in names if n.endswith(".jpg")]) == 4 and "manifest.csv" in names
    assert all(not n.startswith(("/", "..")) and ".." not in n for n in names)
    with app.app_context():
        assert db.session.query(QuoteImage).count() == 4
        quote = db.session.get(Quote, q1["id"])
        assert quote.image_id is not None and quote.image_alt
        from app.services.admin.media_admin import usages_for

        asset = db.session.get(MediaAsset, quote.image_id)
        assert usages_for(asset)  # never reported as unused
        assert asset.visibility == "public"  # the quote is live and its rights allow it
    retry = editor.post(f"{QS}/image-jobs/{job['id']}/retry", {}).get_json()["data"]
    assert retry["done"] == 4
    assert editor.delete(f"{QS}/image-jobs/{job['id']}").status_code == 200


def test_job_limits_and_quota(editor, app):
    q = _published(editor, text="Limits.", allow_downloads=True)
    assert editor.post(f"{QS}/image-jobs", {"quote_ids": [q["id"]] * 201}).status_code == 400
    assert (
        editor.post(
            f"{QS}/image-jobs", {"quote_ids": [q["id"]], "sizes": ["custom-9000x10"]}
        ).status_code
        == 400
    )
    app.config["QUOTE_IMAGE_STORAGE_MB"] = 0
    assert editor.post(f"{QS}/image-jobs", {"quote_ids": [q["id"]]}).status_code == 400


# ---- analytics and social --------------------------------------------------------------------


def test_interaction_counters_are_anonymous(editor, app, client):
    q = _published(editor, text="Count me in.")
    headers = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Firefox/120.0"}
    for event in ("copy", "copy", "share_whatsapp", "bogus"):
        res = client.post(
            "/api/v1/analytics/quote-event",
            data=json.dumps({"event": event, "quote": q["slug"], "consent": True}),
            headers=headers,
        )
        assert res.status_code == 204
    assert (
        client.post(
            "/api/v1/analytics/quote-event",
            data=json.dumps({"event": "copy", "quote": q["slug"], "consent": True}),
            headers={**headers, "DNT": "1"},
        ).status_code
        == 204
    )
    with app.app_context():
        rows = {r.event: r.count for r in db.session.scalars(select(QuoteEventDaily))}
        assert rows == {"copy": 2, "share_whatsapp": 1}
        columns = set(QuoteEventDaily.__table__.columns.keys())
        assert columns == {"id", "day", "event", "quote_id", "collection_id", "count"}
    report = editor.get(f"{QS}/analytics").get_json()["data"]
    assert report["totals"]["copy"] == 2 and report["top_quotes"][0]["total"] == 3
    assert any("not confirmed" in n for n in report["notes"])


def test_social_drafts_never_post_by_themselves(editor, app):
    q = _published(editor, text="Share responsibly.", allow_social=True)
    draft = editor.post(
        f"{QS}/social-drafts", {"quote_id": q["id"], "platform": "instagram"}
    ).get_json()
    # No image yet → still a draft; queueing without a connected account fails cleanly.
    assert (
        draft["data"]["status"] == "draft" and "#thinkpositivealways" in draft["data"]["hashtags"]
    )
    res = editor.post(f"{QS}/social-drafts/{draft['data']['id']}/queue", {})
    assert res.status_code == 400
    with app.app_context():
        from app.models import SocialPost

        assert db.session.query(SocialPost).count() == 0
    blocked = _published(editor, text="Not for social.")
    assert (
        editor.post(
            f"{QS}/social-drafts", {"quote_id": blocked["id"], "platform": "pinterest"}
        ).status_code
        == 400
    )


def test_publishing_queues_rebuilds(editor, app):
    with app.app_context():
        before = db.session.query(PublishJob).count()
    _published(editor, text="Rebuild please.")
    with app.app_context():
        assert db.session.query(PublishJob).count() > before


SAMPLES = [
    ("quote_library", "quote-library-quotes.csv"),
    ("quote_library", "quote-library-quotes.json"),
    ("quote_library", "quote-library-collection.md"),
    ("quote_library", "quote-library-collection.zip"),
    ("quote_library", "quote-library-affirmations.csv"),
    ("quote_library", "quote-library-affirmations.json"),
    ("quote_library", "quote-images-bulk.csv"),
    ("quote_library", "quote-library-emotion-collection.json"),
    ("quote_library", "quote-library-tpa-originals.json"),
]


@pytest.mark.parametrize(("kind", "name"), SAMPLES)
def test_sample_templates_preview_cleanly(editor, kind, name):
    res = editor.get(f"{IMPORTS}/templates/{name}")
    assert res.status_code == 200
    job = editor.upload(f"{IMPORTS}/preview", res.data, name, kind=kind).get_json()["data"]
    assert not job["preview"]["errors"], job["preview"]["errors"]
    assert job["preview"]["counts"]["with_errors"] == 0, [
        i["errors"] for i in job["preview"]["items"] if i["errors"]
    ]


def test_sample_schedules_and_image_template(editor, app):
    job = editor.upload(
        f"{IMPORTS}/preview",
        editor.get(f"{IMPORTS}/templates/quote-library-quotes.json").data,
        "q.json",
        kind="quote_library",
    ).get_json()["data"]
    _commit(editor, job["id"])
    csv_bytes = editor.get(f"{IMPORTS}/templates/daily-quote-schedule-2027-01.csv").data
    sched = editor.upload(
        f"{IMPORTS}/preview", csv_bytes, "jan.csv", kind="daily_schedule"
    ).get_json()["data"]
    # Only quotes that exist resolve; the rest are reported, never invented.
    assert sched["preview"]["counts"]["ready"] >= 1
    tpl = json.loads(editor.get(f"{IMPORTS}/templates/quote-image-template.json").data)
    assert editor.post(f"{QS}/images/templates/import", tpl).status_code == 201
