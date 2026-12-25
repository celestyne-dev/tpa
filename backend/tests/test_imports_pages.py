"""Publishing Studio: page imports (new draft pages only; built-in pages protected)."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select

from app.extensions import db
from app.models import Page, PublishJob


def _preview(api, text, filename="page.md"):
    return api.post(
        "/api/v1/admin/imports/preview", json={"kind": "page", "text": text, "filename": filename}
    )


def _commit(api, job_id, **body):
    return api.post(f"/api/v1/admin/imports/{job_id}/commit", json=body)


def _template(api):
    res = api.get("/api/v1/admin/imports/templates/page-example.md")
    assert res.status_code == 200
    return res.get_data(as_text=True)


@pytest.fixture()
def manager(app, as_role):
    return as_role("super_admin")


def _pages(app):
    with app.app_context():
        return db.session.scalar(select(func.count()).select_from(Page))


def test_markdown_page_imports_as_a_draft_with_sections(app, manager):
    before = _pages(app)
    job = _preview(manager, _template(manager)).get_json()["data"]
    item = job["preview"]["items"][0]
    assert item["errors"] == [], item["errors"]
    assert item["summary"]["sections"] == ["rich_text", "faq"]
    assert _pages(app) == before  # the builder check ran in a rolled-back savepoint
    assert _commit(manager, job["id"]).status_code == 200
    with app.app_context():
        page = db.session.scalar(select(Page).where(Page.slug == "example-work-with-us"))
        assert page.status == "draft" and page.published_at is None
        types = [s.section_type for s in page.sections]
        assert types == ["rich_text", "faq"]
        faq = next(s for s in page.sections if s.section_type == "faq")
        assert len(faq.content["items"]) == 2
        assert page.seo_title == "Work with Think Positive Always"
        assert db.session.scalar(select(func.count()).select_from(PublishJob)) == 0


@pytest.mark.parametrize("slug", ["privacy-policy", "terms", "about", "contact"])
def test_built_in_and_legal_pages_cannot_be_replaced(app, manager, slug):
    text = _template(manager).replace("slug: example-work-with-us", f"slug: {slug}")
    item = _preview(manager, text).get_json()["data"]["preview"]["items"][0]
    assert any("built-in page" in e for e in item["errors"]), item["errors"]


def test_existing_pages_and_update_mode_are_refused(app, manager):
    assert (
        _commit(manager, _preview(manager, _template(manager)).get_json()["data"]["id"]).status_code
        == 200
    )
    item = _preview(manager, _template(manager)).get_json()["data"]["preview"]["items"][0]
    assert any(e.startswith("Slug:") for e in item["errors"])
    text = _template(manager).replace("mode: create", "mode: update")
    item = _preview(manager, text).get_json()["data"]["preview"]["items"][0]
    assert any("Only new pages" in e for e in item["errors"])


def test_unsafe_page_content_is_refused(app, manager):
    text = _template(manager).replace("## How we can work together", "<script>alert(1)</script>")
    job = _preview(manager, text).get_json()["data"]
    assert any("raw HTML" in e for e in job["preview"]["items"][0]["errors"])
    assert _commit(manager, job["id"]).status_code == 400


def test_page_undo(app, manager):
    before = _pages(app)
    job = _preview(manager, _template(manager)).get_json()["data"]
    assert _commit(manager, job["id"]).status_code == 200
    assert manager.post(f"/api/v1/admin/imports/{job['id']}/undo").status_code == 200
    assert _pages(app) == before


def test_page_imports_need_page_permissions(app, as_role):
    writer = as_role("content_writer")
    assert _preview(writer, "---\ntitle: x\n---\n\nHi").status_code == 403
