"""Publishing Studio: bulk publishing (check, explicit confirmation, per-item results)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.extensions import db
from app.models import Article, AuditLog, PublishJob


def _draft(app, slug, *, ready=True, content_type="article"):
    from app.models import Author, MediaAsset, Topic

    with app.app_context():
        article = Article(
            content_type=content_type,
            title=f"Draft {slug}",
            slug=slug,
            excerpt="An excerpt." if ready else "",
            body=[{"type": "paragraph", "text": "Body."}],
            status="draft",
            author=db.session.scalar(select(Author)),
            primary_topic=db.session.scalar(select(Topic)),
            featured_image_id=db.session.scalar(
                select(MediaAsset.id).where(MediaAsset.mime_type == "image/png")
            ),
        )
        db.session.add(article)
        db.session.commit()
        return article.id


@pytest.fixture()
def editor(seeded, as_role):
    return as_role("editor")


def _check(api, items):
    return api.post("/api/v1/admin/bulk-publish/check", json={"items": items})


def _publish(api, items, **extra):
    body = {"items": items, "confirm": True, "expected_count": len(items), **extra}
    return api.post("/api/v1/admin/bulk-publish", json=body)


def test_check_reports_readiness_without_changing_anything(seeded, editor):
    ok, bad = _draft(seeded, "ready-one"), _draft(seeded, "not-ready", ready=False)
    res = _check(editor, [{"type": "article", "id": ok}, {"type": "article", "id": bad}])
    assert res.status_code == 200, res.get_json()
    data = res.get_json()["data"]
    assert data["ready"] == 1 and data["not_ready"] == 1
    assert any("excerpt" in p for p in data["items"][1]["problems"])
    with seeded.app_context():
        assert {
            a.status for a in db.session.scalars(select(Article).where(Article.id.in_([ok, bad])))
        } == {"draft"}


def test_publishes_ready_items_and_reports_the_rest(seeded, editor):
    ok = _draft(seeded, "ready-a")
    quotes = _draft(seeded, "ready-quotes", content_type="quotes")
    bad = _draft(seeded, "not-ready-b", ready=False)
    items = [{"type": "article", "id": i} for i in (ok, quotes, bad)]
    res = _publish(editor, items)
    assert res.status_code == 200, res.get_json()
    data = res.get_json()["data"]
    assert data["published"] == 2 and data["failed"] == 1
    assert [r["ok"] for r in data["items"]] == [True, True, False]
    with seeded.app_context():
        assert db.session.get(Article, ok).status == "published"
        assert db.session.get(Article, quotes).status == "published"
        assert db.session.get(Article, bad).status == "draft"
        assert db.session.scalar(select(PublishJob)) is not None  # normal site rebuild
        audit = db.session.scalar(
            select(AuditLog).where(AuditLog.action == "content.bulk_published")
        )
        assert audit.details["requested"] == 3


def test_bulk_scheduling(seeded, editor):
    ok = _draft(seeded, "later")
    when = (datetime.now(UTC) + timedelta(days=3)).replace(microsecond=0).isoformat()
    data = _publish(editor, [{"type": "article", "id": ok}], publish_at=when).get_json()["data"]
    assert data["items"][0]["status"] == "scheduled"
    with seeded.app_context():
        assert db.session.get(Article, ok).status == "scheduled"


def test_confirmation_and_expected_count_are_required(seeded, editor):
    ok = _draft(seeded, "guarded")
    items = [{"type": "article", "id": ok}]
    assert editor.post("/api/v1/admin/bulk-publish", json={"items": items}).status_code == 400
    res = editor.post(
        "/api/v1/admin/bulk-publish", json={"items": items, "confirm": True, "expected_count": 2}
    )
    assert res.status_code == 400
    with seeded.app_context():
        assert db.session.get(Article, ok).status == "draft"


def test_permissions(seeded, as_role):
    ok = _draft(seeded, "perm")
    writer = as_role("content_writer")
    assert _check(writer, [{"type": "article", "id": ok}]).status_code == 403
    assert _publish(writer, [{"type": "article", "id": ok}]).status_code == 403


def test_courses_use_course_readiness(seeded, editor):
    from .test_courses_admin import create_course

    course = create_course(editor)
    data = _check(editor, [{"type": "course", "id": course["id"]}]).get_json()["data"]
    assert data["items"][0]["ready"] is False
    assert any("lesson" in p for p in data["items"][0]["problems"])


def test_limits_and_bad_input(seeded, editor):
    assert _check(editor, []).status_code == 400
    assert _check(editor, [{"type": "product", "id": 1}]).status_code == 400
    many = [{"type": "article", "id": i} for i in range(1, 52)]
    assert _check(editor, many).status_code == 400
