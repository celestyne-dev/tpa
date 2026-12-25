"""Saved content templates: library, ownership, placeholders, use (drafts only), save-as."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.extensions import db
from app.models import (
    Article,
    AuditLog,
    Campaign,
    ContentTemplate,
    Course,
    CourseEnrollment,
    LearningPath,
    Page,
    Product,
)

T = "/api/v1/admin/templates"
SYSTEM = [
    "personal-growth-article",
    "listicle",
    "step-by-step-guide",
    "six-module-course",
    "masterclass",
    "seven-day-challenge",
    "twenty-one-day-challenge",
    "learning-path",
    "ebook",
    "workbook",
    "journal",
    "weekly-newsletter",
    "quote-collection",
    "affirmation-collection",
    "landing-page",
]


@pytest.fixture()
def admin(as_role):
    return as_role("administrator")


def test_every_system_template_creates_an_independent_draft(seeded, admin):
    listing = admin.get(T).get_json()["data"]
    keys = {i["id"][7:] for i in listing["items"] if i["scope"] == "system"}
    assert set(SYSTEM) <= keys
    for n, key in enumerate(SYSTEM):
        res = admin.post(
            f"{T}/system:{key}/use",
            json={
                "values": {
                    "title": f"Template draft {n}",
                    "topic": "rest",
                    "audience": "Busy parents",
                }
            },
        )
        assert res.status_code == 201, (key, res.get_json())
        data = res.get_json()["data"]
        assert data["created"], key
        assert "title" not in data["unresolved"]
    with seeded.app_context():
        new = Article.title.like("Template draft%")
        assert db.session.scalar(select(db.func.count(Article.id)).where(new)) == 5
        assert not db.session.scalar(select(Article.id).where(new, Article.status != "draft"))
        assert all(c.status == "draft" for c in db.session.scalars(select(Course)))
        assert all(
            p.status == "draft" and p.sales_status != "on_sale"
            for p in db.session.scalars(select(Product).where(Product.title.like("Template%")))
        )
        assert all(
            c.status == "draft" and c.scheduled_at is None and c.queued_at is None
            for c in db.session.scalars(select(Campaign))
        )
        assert db.session.scalar(select(db.func.count(LearningPath.id))) == 1
        assert db.session.scalar(select(db.func.count(CourseEnrollment.id))) == 0
        # Products from templates carry no prices or files.
        for product in db.session.scalars(
            select(Product).where(Product.title.like("Template draft%"))
        ):
            assert not product.prices and not product.files
        assert db.session.scalar(select(Page).where(Page.title == "Template draft 14")) is not None


def test_unfilled_placeholders_block_publication(seeded, admin):
    res = admin.post(
        f"{T}/system:personal-growth-article/use", json={"values": {"title": "Rest well"}}
    )
    data = res.get_json()["data"]
    assert {"topic", "audience", "introduction"} <= set(data["unresolved"])
    article_id = data["created"][0]["id"]
    res = admin.post(f"/api/v1/admin/articles/{article_id}/publish", json={})
    assert res.status_code == 400 and "placeholders" in str(res.get_json()).lower()


def test_placeholder_values_are_plain_text_only(seeded, admin):
    for bad in ("{{ evil }}", "line\nbreak", "back\\slash", "<script>alert(1)</script>"):
        res = admin.post(f"{T}/system:listicle/use", json={"values": {"title": bad}})
        assert res.status_code == 400, bad
    ok = admin.post(
        f"{T}/system:listicle/use", json={"values": {"title": 'The "small" step', "edition": "x"}}
    )
    assert ok.status_code == 201
    with seeded.app_context():
        assert (
            db.session.scalar(select(Article).where(Article.title == "The ”small” step"))
            is not None
        )


def test_private_shared_ownership_and_versions(seeded, admin, as_role):
    files = {
        "article.md": '---\nschema: tpa.article/1\ntitle: "{{ title }}"\n---\n\nBody about {{ topic }}.\n'
    }
    res = admin.post(
        T, json={"name": "My outline", "content_type": "article", "package": {"files": files}}
    )
    assert res.status_code == 201, res.get_json()
    mine = res.get_json()["data"]
    assert (
        mine["visibility"] == "private"
        and mine["version"] == 1
        and mine["placeholders"] == ["title", "topic"]
    )
    other = as_role("editor", email="other@example.org")
    assert other.get(f"{T}/{mine['id']}").status_code == 404  # private
    admin.patch(f"{T}/{mine['id']}", json={"visibility": "shared", "version": 1})
    assert other.get(f"{T}/{mine['id']}").status_code == 200
    assert other.patch(f"{T}/{mine['id']}", json={"name": "Hijack"}).status_code == 403
    copy = other.post(f"{T}/{mine['id']}/duplicate", json={}).get_json()["data"]
    assert copy["owner"]["name"] and copy["visibility"] == "private"
    # Editing the template never changes content made from it.
    made = admin.post(
        f"{T}/{mine['id']}/use", json={"values": {"title": "First", "topic": "sleep"}}
    ).get_json()["data"]
    admin.patch(
        f"{T}/{mine['id']}",
        json={"package": {"files": {"article.md": files["article.md"].replace("Body", "Changed")}}},
    )
    with seeded.app_context():
        article = db.session.get(Article, made["created"][0]["id"])
        assert "Changed" not in str(article.body) and "sleep" in str(article.body)
    assert admin.patch(f"{T}/{mine['id']}", json={"name": "x", "version": 1}).status_code == 409
    assert admin.patch(f"{T}/system:listicle", json={"name": "x"}).status_code == 403
    assert admin.post(f"{T}/{mine['id']}/archive", json={}).status_code == 200
    assert admin.post(f"{T}/{mine['id']}/use", json={}).status_code == 409
    with seeded.app_context():
        actions = set(
            db.session.scalars(
                select(AuditLog.action).where(AuditLog.resource_type == "content_template")
            )
        )
        assert {
            "content_template.created",
            "content_template.updated",
            "content_template.archived",
        } <= actions


def test_types_follow_create_permissions(seeded, as_role):
    analyst = as_role("analyst")
    assert analyst.get(T).status_code == 403
    writer = as_role("content_writer")
    types = writer.get(T).get_json()["data"]["types"]
    assert "article" in types and "product" not in types
    assert writer.post(f"{T}/system:ebook/use", json={}).status_code in (403, 404)


def test_invalid_template_packages_are_refused(seeded, admin):
    bad = {"article.md": "---\nschema: tpa.article/1\n---\n"}
    assert (
        admin.post(
            T, json={"name": "x", "content_type": "article", "package": {"files": bad}}
        ).status_code
        == 400
    )
    traversal = {"../evil.md": "x"}
    assert (
        admin.post(
            T, json={"name": "x", "content_type": "article", "package": {"files": traversal}}
        ).status_code
        == 400
    )
    binary = {"a.pdf": "%PDF"}
    assert (
        admin.post(
            T, json={"name": "x", "content_type": "article", "package": {"files": binary}}
        ).status_code
        == 400
    )
    with seeded.app_context():
        assert db.session.scalar(select(db.func.count(ContentTemplate.id))) == 0


def test_save_as_template_strips_sensitive_data(seeded, admin):
    from .test_commerce_catalogue import _create, _upload
    from .test_courses_admin import COURSES, add_lesson, add_module, create_course, lesson_body

    product = _create(admin, "Rest Workbook", short_description="A workbook.")
    assert _upload(admin, product["id"], name="paid.pdf", title="Paid file").status_code == 201
    admin.post(
        f"/api/v1/admin/products/{product['id']}/prices", {"currency": "USD", "amount_minor": 900}
    )
    res = admin.post(
        f"{T}/from-content",
        json={"source_type": "product", "source_id": product["id"], "name": "Workbook base"},
    )
    assert res.status_code == 201, res.get_json()
    pkg = res.get_json()["data"]["package"]["files"]
    text = " ".join(pkg.values())
    assert (
        "paid.pdf" not in text
        and "900" not in text
        and "prices" not in text
        and "files:" not in text
    )
    course = create_course(admin, "Rest Course", outcomes=["Rest"])
    module = add_module(admin, course["id"])
    add_lesson(admin, course["id"], module["id"], "Lesson one", body=lesson_body())
    res = admin.post(
        f"{T}/from-content",
        json={"source_type": "course", "source_id": course["id"], "name": "Rest base"},
    )
    assert res.status_code == 201, res.get_json()
    t = res.get_json()["data"]
    assert t["content_type"] == "course" and any("lessons/" in f for f in t["files"])
    made = admin.post(f"{T}/{t['id']}/use", json={}).get_json()["data"]
    with seeded.app_context():
        copy = db.session.get(Course, made["created"][0]["id"])
        assert copy.status == "draft" and copy.id != course["id"] and copy.product_id is None
        assert db.session.scalar(select(db.func.count(CourseEnrollment.id))) == 0
    _ = COURSES


def test_template_export_import_round_trip(seeded, admin):
    res = admin.get(f"{T}/system:landing-page/export")
    assert res.status_code == 200 and b"tpa.template/1" in res.data
    imported = admin.post(f"{T}/import", json={"text": res.data.decode()})
    assert imported.status_code == 201 and imported.get_json()["data"]["visibility"] == "private"
