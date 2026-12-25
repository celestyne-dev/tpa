"""Publishing Studio: article imports (Markdown, JSON, ZIP bundles), exports, duplication."""

from __future__ import annotations

import io
import json
import zipfile

import pytest
from sqlalchemy import func, select

from app.extensions import db
from app.models import Article, AuditLog, ContentImport, MediaAsset, PublishJob, Tag

from .conftest import csrf, make_photo, make_zip

ARTICLE = """---
schema: tpa.article/1
slug: imported-article
title: "An Imported Article"
excerpt: "A short summary."
tags: [imported-tag]
seo:
  title: "Imported SEO title"
  meta_description: "Imported meta description."
---

First paragraph with **bold** and a [link](https://example.org).

## A heading

- one
- two

> [!TIP] Remember
> Small steps count.

| A | B |
| --- | --- |
| 1 | 2 |
"""


def _preview_text(api, text, kind="article", filename="a.md"):
    return api.post(
        "/api/v1/admin/imports/preview", json={"kind": kind, "text": text, "filename": filename}
    )


def _preview_file(api, data, filename, kind="article"):
    return api.c.post(
        "/api/v1/admin/imports/preview",
        data={"kind": kind, "file": (io.BytesIO(data), filename)},
        headers=csrf(api.c),
        content_type="multipart/form-data",
    )


def _commit(api, job_id, **body):
    return api.post(f"/api/v1/admin/imports/{job_id}/commit", json=body)


def _count(app, model, *where):
    with app.app_context():
        return db.session.scalar(select(func.count()).select_from(model).where(*where))


@pytest.fixture()
def editor(app, as_role):
    return as_role("editor")


# ---- happy path ---------------------------------------------------------------------------


def test_markdown_import_previews_then_creates_a_draft(app, editor):
    res = _preview_text(editor, ARTICLE)
    assert res.status_code == 201, res.get_json()
    job = res.get_json()["data"]
    item = job["preview"]["items"][0]
    assert job["status"] == "previewed"
    assert item["errors"] == [] and item["slug"] == "imported-article"
    assert item["summary"]["status"] == "draft"
    assert [b["type"] for b in item["summary"]["outline"]] == [
        "paragraph",
        "heading",
        "list",
        "callout",
        "table",
    ]
    assert _count(app, Article, Article.slug == "imported-article") == 0  # preview saves nothing

    res = _commit(editor, job["id"])
    assert res.status_code == 200, res.get_json()
    data = res.get_json()["data"]
    assert data["status"] == "committed"
    with app.app_context():
        article = db.session.scalar(select(Article).where(Article.slug == "imported-article"))
        assert article.status == "draft" and article.published_at is None
        assert article.seo_title == "Imported SEO title"
        assert [t.name for t in article.tags] == ["imported-tag"]  # editors manage tags
        assert article.body[0]["text"].startswith("First paragraph with **bold**")
        assert db.session.scalar(select(func.count()).select_from(PublishJob)) == 0
        actions = set(db.session.scalars(select(AuditLog.action)))
        assert {"import.previewed", "import.committed", "article.created"} <= actions
        job_row = db.session.get(ContentImport, data["id"])
        assert job_row.staged_key is None  # staged package removed after commit


def test_status_published_is_ignored_and_the_article_stays_a_draft(app, editor):
    text = ARTICLE.replace("slug: imported-article", "slug: sneaky\nstatus: published")
    job = _preview_text(editor, text).get_json()["data"]
    assert any("imports always create drafts" in w for w in job["preview"]["items"][0]["warnings"])
    assert _commit(editor, job["id"]).status_code == 200
    with app.app_context():
        article = db.session.scalar(select(Article).where(Article.slug == "sneaky"))
        assert article.status == "draft" and article.first_published_at is None


def test_json_import_with_body_markdown(app, editor):
    doc = {
        "schema": "tpa.article/1",
        "slug": "json-article",
        "title": "JSON article",
        "body_markdown": "Hello **world**.\n\n### Small heading",
    }
    job = _preview_text(editor, json.dumps(doc), filename="a.json").get_json()["data"]
    assert job["preview"]["items"][0]["errors"] == []
    assert _commit(editor, job["id"]).status_code == 200
    with app.app_context():
        body = db.session.scalar(select(Article.body).where(Article.slug == "json-article"))
    assert body == [
        {"type": "paragraph", "text": "Hello **world**."},
        {"type": "heading", "level": 3, "text": "Small heading"},
    ]


def test_title_and_slug_can_come_from_the_first_heading(app, editor):
    job = _preview_text(editor, "# My Pasted Draft\n\nJust text.").get_json()["data"]
    item = job["preview"]["items"][0]
    assert item["title"] == "My Pasted Draft" and item["slug"] == "my-pasted-draft"
    assert item["errors"] == []


# ---- invalid content ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body, message",
    [
        ("<script>alert(1)</script>", "raw HTML is not allowed"),
        ("Hello <img src=x onerror=alert(1)>", "raw HTML is not allowed"),
        ("[click](javascript:alert(1))", "javascript"),
        ("```\ncode\n```", "code blocks are not supported"),
        ("![x](https://evil.example/x.png)", "web addresses are not downloaded"),
        ("![x](media:999999)", "not an active public image"),
        ("::: unknown\nx\n:::", "is not a supported block"),
    ],
)
def test_malicious_or_unsupported_markdown_is_refused(app, editor, body, message):
    text = f"---\ntitle: Bad\nslug: bad-{abs(hash(body)) % 10000}\n---\n\n{body}\n"
    job = _preview_text(editor, text).get_json()["data"]
    errors = " ".join(job["preview"]["items"][0]["errors"])
    assert message in errors, errors
    res = _commit(editor, job["id"])
    assert res.status_code == 400
    assert _count(app, Article, Article.title == "Bad") == 0


@pytest.mark.parametrize(
    "front, message",
    [
        ("title: [unclosed", "not valid YAML"),
        ("a: &x [1]\nb: *x", "anchors and aliases"),
        ("- just\n- a list", "key: value"),
        ("title: !!python/object/apply:os.system ['echo hi']", "not valid YAML"),
    ],
)
def test_unsafe_or_invalid_yaml_is_refused(app, editor, front, message):
    job = _preview_text(editor, f"---\n{front}\n---\n\nBody").get_json()["data"]
    errors = " ".join(job["preview"]["items"][0]["errors"])
    assert message in errors, errors


def test_missing_title_is_an_error(app, editor):
    job = _preview_text(editor, "---\nslug: no-title\n---\n\nBody").get_json()["data"]
    assert any("title is required" in e for e in job["preview"]["items"][0]["errors"])


def test_oversized_text_is_refused(app, editor):
    res = _preview_text(editor, "x" * (1024 * 1024 + 10))
    assert res.status_code == 400


# ---- slugs and duplicates -------------------------------------------------------------------


def test_slug_conflict_can_be_resolved_in_the_preview(app, editor):
    assert (
        _commit(editor, _preview_text(editor, ARTICLE).get_json()["data"]["id"]).status_code == 200
    )
    second = ARTICLE.replace("An Imported Article", "Another one")
    job = _preview_text(editor, second).get_json()["data"]
    assert any("already used" in e for e in job["preview"]["items"][0]["errors"])
    assert _commit(editor, job["id"]).status_code == 400
    res = _commit(editor, job["id"], items=[{"index": 0, "slug": "imported-article-2"}])
    assert res.status_code == 200, res.get_json()
    assert _count(app, Article, Article.slug == "imported-article-2") == 1


def test_the_same_package_twice_needs_explicit_confirmation(app, editor):
    text = ARTICLE.replace("slug: imported-article\n", "")  # slug from title: still a conflict
    first = _preview_text(editor, ARTICLE).get_json()["data"]
    assert _commit(editor, first["id"]).status_code == 200
    again = _preview_text(editor, ARTICLE).get_json()["data"]
    assert again["preview"]["duplicate_of"] == first["id"]
    res = _commit(editor, again["id"], items=[{"index": 0, "slug": "copy-of-it"}])
    assert res.status_code == 409
    res = _commit(
        editor, again["id"], items=[{"index": 0, "slug": "copy-of-it"}], allow_duplicate=True
    )
    assert res.status_code == 200
    assert text  # noqa: B018 - documents that a slug-less copy would also conflict


# ---- ZIP packages ---------------------------------------------------------------------------


def _bundle():
    manifest = (
        "schema: tpa.bundle/1\ndefaults:\n  tags: [batch]\n"
        "items:\n  - file: articles/one.md\n  - file: articles/two.md\n    subtitle: From manifest\n"
    )
    one = (
        "---\nslug: zip-one\ntitle: Zip one\nfeatured_image:\n  file: ../media/p.jpg\n"
        '  alt: A photo\n---\n\nText.\n\n![Inline](../media/p.jpg "Cap")\n'
    )
    two = "---\nslug: zip-two\ntitle: Zip two\n---\n\nMore text.\n"
    return make_zip(
        {
            "bundle/manifest.yaml": manifest,
            "bundle/articles/one.md": one,
            "bundle/articles/two.md": two,
            "bundle/media/p.jpg": make_photo(800, 600),
        }
    )


def test_zip_bundle_imports_articles_and_images_then_undo_removes_them(app, editor):
    media_before = _count(app, MediaAsset)
    res = _preview_file(editor, _bundle(), "bundle.zip")
    assert res.status_code == 201, res.get_json()
    job = res.get_json()["data"]
    assert [i["errors"] for i in job["preview"]["items"]] == [[], []]
    res = _commit(editor, job["id"])
    assert res.status_code == 200, res.get_json()
    records = res.get_json()["data"]["records"]
    assert [r["type"] for r in records] == ["media", "article", "article"]
    with app.app_context():
        one = db.session.scalar(select(Article).where(Article.slug == "zip-one"))
        two = db.session.scalar(select(Article).where(Article.slug == "zip-two"))
        media_id = records[0]["id"]
        assert one.featured_image_id == media_id
        assert one.body[1] == {
            "type": "image",
            "media_id": media_id,
            "align": "center",
            "alt": "Inline",
            "caption": "Cap",
        }
        assert two.subtitle == "From manifest"
        assert {t.name for t in two.tags} == {"batch"}
    assert _count(app, MediaAsset) == media_before + 1

    res = editor.post(f"/api/v1/admin/imports/{job['id']}/undo")
    assert res.status_code == 200, res.get_json()
    assert _count(app, Article, Article.slug.in_(["zip-one", "zip-two"])) == 0
    assert _count(app, MediaAsset) == media_before


def test_a_failure_mid_import_leaves_no_records_or_files(app, editor, monkeypatch):
    from app.services.admin import article_admin

    original = article_admin.create_article
    calls = []

    def flaky(data, actor):
        calls.append(data["slug"])
        if len(calls) == 2:
            raise RuntimeError("database went away")
        return original(data, actor)

    monkeypatch.setattr(article_admin, "create_article", flaky)
    media_before = _count(app, MediaAsset)
    job = _preview_file(editor, _bundle(), "bundle.zip").get_json()["data"]
    assert _commit(editor, job["id"]).status_code == 500
    assert _count(app, Article, Article.slug.in_(["zip-one", "zip-two"])) == 0
    assert _count(app, MediaAsset) == media_before
    media_root = app.config["MEDIA_ROOT"]
    import pathlib

    public = pathlib.Path(media_root) / "public"
    assert not public.exists() or not any(p.is_file() for p in public.rglob("*"))
    with app.app_context():
        row = db.session.get(ContentImport, job["id"])
        assert row.status == "previewed" and "RuntimeError" in row.error


@pytest.mark.parametrize(
    "entries, message",
    [
        ({"../evil.md": "x"}, "not a safe relative path"),
        ({"/abs.md": "x"}, "not a safe relative path"),
        ({"a\\b.md": "x"}, "not a safe relative path"),
        ({"A.md": "x", "a.md": "y"}, "appears more than once"),
    ],
)
def test_unsafe_zip_paths_are_refused(app, editor, entries, message):
    res = _preview_file(editor, make_zip(entries), "p.zip")
    assert res.status_code == 400
    assert message in json.dumps(res.get_json())


def test_zip_bomb_and_symlinks_are_refused(app, editor):
    bomb = make_zip({"big.md": "a" * (5 * 1024 * 1024)})
    res = _preview_file(editor, bomb, "bomb.zip")
    assert res.status_code == 400 and "suspiciously" in json.dumps(res.get_json())

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        info = zipfile.ZipInfo("link.md")
        info.external_attr = (0o120777 << 16) | 0
        archive.writestr(info, "/etc/passwd")
    res = _preview_file(editor, buffer.getvalue(), "link.zip")
    assert res.status_code == 400 and "link" in json.dumps(res.get_json())


def test_too_many_entries_and_not_a_zip(app, editor):
    many = make_zip({f"f{i}.md": "x" for i in range(501)})
    assert _preview_file(editor, many, "many.zip").status_code == 400
    assert _preview_file(editor, b"PK\x03\x04garbage", "x.zip").status_code == 400
    assert _preview_file(editor, b"MZ\x90\x00", "x.exe").status_code == 400


# ---- permissions, cancel, undo guards -------------------------------------------------------


def test_permissions_are_enforced(app, as_role, editor):
    viewer = as_role("moderator")
    assert _preview_text(viewer, ARTICLE).status_code == 403
    job = _preview_text(editor, ARTICLE).get_json()["data"]
    other = as_role("editor", email="other-editor@example.org")
    assert _commit(other, job["id"]).status_code == 403
    assert _count(app, Article, Article.slug == "imported-article") == 0


def test_cancel_removes_the_staged_package(app, editor):
    job = _preview_text(editor, ARTICLE).get_json()["data"]
    with app.app_context():
        key = db.session.get(ContentImport, job["id"]).staged_key
    res = editor.post(f"/api/v1/admin/imports/{job['id']}/cancel")
    assert res.get_json()["data"]["status"] == "cancelled"
    import pathlib

    assert not (pathlib.Path(app.config["MEDIA_ROOT"]) / "private" / key).exists()
    assert _commit(editor, job["id"]).status_code == 409


def test_undo_refuses_when_an_imported_draft_was_edited(app, editor):
    job = _preview_text(editor, ARTICLE).get_json()["data"]
    data = _commit(editor, job["id"]).get_json()["data"]
    article_id = data["records"][0]["id"]
    res = editor.patch(f"/api/v1/admin/articles/{article_id}", json={"title": "Edited"})
    assert res.status_code == 200, res.get_json()
    res = editor.post(f"/api/v1/admin/imports/{job['id']}/undo")
    assert res.status_code == 409
    assert _count(app, Article, Article.id == article_id) == 1


def test_history_lists_imports(app, editor):
    _preview_text(editor, ARTICLE)
    res = editor.get("/api/v1/admin/imports")
    assert res.status_code == 200
    assert res.get_json()["data"]["items"][0]["status"] == "previewed"
    kinds = editor.get("/api/v1/admin/imports/kinds").get_json()["data"]
    assert "article" in [k["kind"] for k in kinds]


# ---- exports, duplication, templates --------------------------------------------------------


def test_markdown_export_reimports_to_the_same_content(app, editor):
    job = _preview_text(editor, ARTICLE).get_json()["data"]
    article_id = _commit(editor, job["id"]).get_json()["data"]["records"][0]["id"]
    res = editor.get(f"/api/v1/admin/articles/{article_id}/export?format=markdown")
    assert res.status_code == 200 and res.mimetype == "text/markdown"
    exported = res.get_data(as_text=True).replace("slug: imported-article", "slug: round-trip")
    job2 = _preview_text(editor, exported).get_json()["data"]
    assert job2["preview"]["items"][0]["errors"] == []
    assert _commit(editor, job2["id"], allow_duplicate=True).status_code == 200
    with app.app_context():
        a = db.session.scalar(select(Article).where(Article.slug == "imported-article"))
        b = db.session.scalar(select(Article).where(Article.slug == "round-trip"))
        assert a.body == b.body and a.seo_title == b.seo_title
        assert [t.id for t in a.tags] == [t.id for t in b.tags]
    res = editor.get(f"/api/v1/admin/articles/{article_id}/export?format=json")
    assert res.status_code == 200 and json.loads(res.get_data())["schema"] == "tpa.article/1"


def test_duplicate_creates_a_draft_copy(app, editor):
    job = _preview_text(editor, ARTICLE).get_json()["data"]
    article_id = _commit(editor, job["id"]).get_json()["data"]["records"][0]["id"]
    res = editor.post(f"/api/v1/admin/articles/{article_id}/duplicate")
    assert res.status_code == 201, res.get_json()
    copy = res.get_json()["data"]
    assert copy["slug"] == "imported-article-copy" and copy["status"] == "draft"
    assert copy["title"].endswith("(copy)")


@pytest.mark.parametrize("name", ["article-example.md", "article-example.json"])
def test_templates_download_and_import_cleanly(app, editor, name):
    res = editor.get(f"/api/v1/admin/imports/templates/{name}")
    assert res.status_code == 200
    job = _preview_text(editor, res.get_data(as_text=True), filename=name).get_json()["data"]
    assert job["preview"]["items"][0]["errors"] == []


def test_bundle_template_imports_cleanly(app, editor):
    res = editor.get("/api/v1/admin/imports/templates/articles-bundle.zip")
    assert res.status_code == 200 and res.mimetype == "application/zip"
    job = _preview_file(editor, res.get_data(), "articles-bundle.zip").get_json()["data"]
    assert job["preview"]["errors"] == []
    assert [i["errors"] for i in job["preview"]["items"]] == [[], []]
    assert _commit(editor, job["id"]).status_code == 200
    assert _count(app, Tag) >= 1


def test_template_names_cannot_escape_the_folder(app, editor):
    assert editor.get("/api/v1/admin/imports/templates/..%2F..%2Fconfig.py").status_code == 404
    assert editor.get("/api/v1/admin/imports/templates/.env").status_code == 404
