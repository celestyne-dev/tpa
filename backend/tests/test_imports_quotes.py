"""Publishing Studio: quote and affirmation imports into draft quote collections."""

from __future__ import annotations

import io
import json

import pytest
from sqlalchemy import func, select

from app.extensions import db
from app.models import Article, MediaAsset, PublishJob

from .conftest import csrf, make_photo, make_zip


def _preview_text(api, text, filename):
    return api.post(
        "/api/v1/admin/imports/preview", json={"kind": "quotes", "text": text, "filename": filename}
    )


def _preview_file(api, data, filename):
    return api.c.post(
        "/api/v1/admin/imports/preview",
        data={"kind": "quotes", "file": (io.BytesIO(data), filename)},
        headers=csrf(api.c),
        content_type="multipart/form-data",
    )


def _commit(api, job_id, **body):
    return api.post(f"/api/v1/admin/imports/{job_id}/commit", json=body)


@pytest.fixture()
def editor(app, as_role):
    return as_role("editor")


def _template(api, name):
    res = api.get(f"/api/v1/admin/imports/templates/{name}")
    assert res.status_code == 200
    return res.get_data(as_text=True)


def test_csv_quotes_become_a_draft_unindexed_collection(app, editor):
    res = _preview_text(editor, _template(editor, "quotes-example.csv"), "quotes.csv")
    # A CSV pasted as text is read as Markdown; upload it as a file instead.
    assert res.status_code == 201
    data = _template(editor, "quotes-example.csv").encode()
    job = _preview_file(editor, data, "quotes.csv").get_json()["data"]
    item = job["preview"]["items"][0]
    assert item["errors"] == [], item["errors"]
    assert item["slug"] == "example-quotes-for-courage"
    assert item["summary"]["quotes"] == 3 and item["summary"]["unverified"] == 3
    warnings = " ".join(item["warnings"])
    assert "attribution(s) are unverified" in warnings
    assert 'no author; shown as "Unknown" for review' in warnings
    assert _commit(editor, job["id"]).status_code == 200
    with app.app_context():
        collection = db.session.scalar(select(Article).where(Article.content_type == "quotes"))
        assert collection.status == "draft" and collection.noindex is True
        assert collection.body[0] == {
            "type": "list",
            "ordered": True,
            "items": [
                "Courage is a habit. — Mary Daly",
                "Begin anywhere. — John Cage",
                "You are allowed to start again. — Unknown",
            ],
        }
        assert db.session.scalar(select(func.count()).select_from(PublishJob)) == 0


def test_affirmations_with_reflection_and_practice(app, editor):
    data = _template(editor, "affirmations-example.csv").encode()
    job = _preview_file(editor, data, "affirmations.csv").get_json()["data"]
    item = job["preview"]["items"][0]
    assert item["errors"] == [], item["errors"]
    assert item["summary"]["kind"] == "affirmations" and item["summary"]["unverified"] == 0
    assert _commit(editor, job["id"]).status_code == 200
    with app.app_context():
        body = db.session.scalar(select(Article.body).where(Article.content_type == "quotes"))
    assert [b["type"] for b in body] == ["list", "pullquote", "paragraph", "exercise", "list"]
    assert body[0]["items"] == ["I am allowed to take up space."]
    assert body[3]["prompt"].startswith("Write down one hard thing")
    assert body[4]["start"] == 2  # numbering continues after the practice


def test_json_collections_with_intro_and_verified_attribution(app, editor):
    job = _preview_text(editor, _template(editor, "quotes-example.json"), "quotes.json")
    job = job.get_json()["data"]
    item = job["preview"]["items"][0]
    assert item["errors"] == [], item["errors"]
    assert item["summary"]["unverified"] == 1  # the second quote has no author
    assert not any("No introduction" in w for w in item["warnings"])
    assert _commit(editor, job["id"]).status_code == 200
    with app.app_context():
        body = db.session.scalar(select(Article.body).where(Article.content_type == "quotes"))
    assert body[0]["type"] == "paragraph"
    assert body[1]["items"][0] == "This too shall pass. — Persian adage, Traditional"


def test_duplicates_within_the_import_and_existing_collections_are_flagged(app, editor):
    data = _template(editor, "quotes-example.csv").encode()
    assert (
        _commit(editor, _preview_file(editor, data, "q.csv").get_json()["data"]["id"]).status_code
        == 200
    )
    again = data.replace(b"example-quotes-for-courage", b"another-collection").replace(
        b"Quotes for Courage", b"Another"
    )
    again += b'"COURAGE is a habit!",Mary Daly,,,Another,another-collection,,,,\n'
    item = _preview_file(editor, again, "q.csv").get_json()["data"]["preview"]["items"][0]
    warnings = " ".join(item["warnings"])
    assert 'already in the collection "Quotes for Courage"' in warnings
    assert "repeats a quote earlier in this import" in warnings


def test_rows_group_into_collections_and_existing_slugs_are_not_changed(app, editor):
    rows = 'text,author,collection\n"One.",A,First set\n"Two.",B,Second set\n"Three.",C,First set\n'
    job = _preview_file(editor, rows.encode(), "q.csv").get_json()["data"]
    assert [i["slug"] for i in job["preview"]["items"]] == ["first-set", "second-set"]
    assert [i["summary"]["quotes"] for i in job["preview"]["items"]] == [2, 1]
    assert _commit(editor, job["id"]).status_code == 200
    job = _preview_file(editor, rows.encode(), "q2.csv").get_json()["data"]
    assert all(
        any("Existing collections are not changed" in e for e in i["errors"])
        for i in job["preview"]["items"]
    )


@pytest.mark.parametrize(
    "rows, message",
    [
        ("author\nX\n", "needs a text"),
        ("text,author\n<b>bold</b>,A\n", "HTML is not allowed"),
        ("text,author\n,A\n", "the text is empty"),
        ("text,author\n" + "x" * 950 + ",A\n", "at most 900 characters"),
    ],
)
def test_invalid_quote_rows(app, editor, rows, message):
    job = _preview_file(editor, rows.encode(), "q.csv").get_json()["data"]
    errors = " ".join(
        job["preview"]["errors"] + [e for i in job["preview"]["items"] for e in i["errors"]]
    )
    assert message in errors, errors
    assert _commit(editor, job["id"]).status_code == 400
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(Article)) == 0


def test_zip_with_images_between_quotes_and_undo(app, editor):
    rows = (
        "text,author,collection,collection_slug,image,alt\n"
        '"One.",A,Pics,pics,,\n"Two.",B,Pics,pics,img/a.jpg,A sunrise\n"Three.",C,Pics,pics,,\n'
    )
    package = make_zip({"quotes.csv": rows, "img/a.jpg": make_photo(600, 400)})
    media_before = None
    with app.app_context():
        media_before = db.session.scalar(select(func.count()).select_from(MediaAsset))
    job = _preview_file(editor, package, "quotes.zip").get_json()["data"]
    assert job["preview"]["items"][0]["errors"] == []
    res = _commit(editor, job["id"])
    assert res.status_code == 200, res.get_json()
    with app.app_context():
        body = db.session.scalar(select(Article.body).where(Article.slug == "pics"))
        assert [b["type"] for b in body] == ["list", "image", "list"]
        assert body[2]["start"] == 3 and body[1]["alt"] == "A sunrise"
    assert editor.post(f"/api/v1/admin/imports/{job['id']}/undo").status_code == 200
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(Article)) == 0
        assert db.session.scalar(select(func.count()).select_from(MediaAsset)) == media_before


def test_markdown_collection_needs_content_type_quotes(app, editor):
    text = "---\ntitle: Some quotes\nslug: some-quotes\n---\n\n1. One — A\n"
    item = _preview_text(editor, text, "q.md").get_json()["data"]["preview"]["items"][0]
    assert any("content_type: quotes" in e for e in item["errors"])
    ok = text.replace("slug: some-quotes", "slug: some-quotes\ncontent_type: quotes")
    item = _preview_text(editor, ok, "q.md").get_json()["data"]["preview"]["items"][0]
    assert item["errors"] == []


def test_quote_imports_need_article_permissions(app, as_role):
    viewer = as_role("moderator")
    assert _preview_file(viewer, b"text\nA\n", "q.csv").status_code == 403
    assert json  # noqa: B018
