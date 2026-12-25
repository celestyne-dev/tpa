"""Publishing Studio tools: bulk media metadata, duplicate report, publishing calendar."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.extensions import db
from app.models import Article, AuditLog, MediaAsset

from .conftest import make_photo


def _upload(api, seed):
    res = api.upload("/api/v1/admin/media", make_photo(seed=seed), filename=f"p{seed}.jpg")
    assert res.status_code in (200, 201), res.get_json()
    return res.get_json()["data"]["id"]


def test_bulk_metadata_updates_each_image_and_reports(app, as_role):
    editor = as_role("editor")
    a, b = _upload(editor, 1), _upload(editor, 2)
    res = editor.post(
        "/api/v1/admin/media/bulk-update",
        json={"ids": [a, b, 999999], "changes": {"credit": "Photo: TPA", "alt_text": "Calm sky"}},
    )
    assert res.status_code == 200, res.get_json()
    data = res.get_json()["data"]
    assert data["updated"] == 2 and [i["ok"] for i in data["items"]] == [True, True, False]
    with app.app_context():
        assert {
            m.credit
            for m in db.session.scalars(select(MediaAsset).where(MediaAsset.id.in_([a, b])))
        } == {"Photo: TPA"}
        assert db.session.scalar(select(AuditLog).where(AuditLog.action == "media.bulk_updated"))


def test_bulk_metadata_validation_and_permissions(app, as_role):
    editor = as_role("editor")
    a = _upload(editor, 3)
    assert (
        editor.post(
            "/api/v1/admin/media/bulk-update",
            json={"ids": [a], "changes": {"visibility": "private"}},
        ).status_code
        == 400
    )
    assert (
        editor.post(
            "/api/v1/admin/media/bulk-update",
            json={"ids": [a], "changes": {"alt_text": "<b>x</b>"}},
        ).status_code
        == 400
    )
    assert (
        editor.post(
            "/api/v1/admin/media/bulk-update", json={"ids": [], "changes": {"credit": "x"}}
        ).status_code
        == 400
    )
    writer = as_role("analyst")
    assert (
        writer.post(
            "/api/v1/admin/media/bulk-update", json={"ids": [a], "changes": {"credit": "x"}}
        ).status_code
        == 403
    )


def test_duplicate_report_groups_without_changing_anything(app, as_role):
    editor = as_role("editor")
    a = _upload(editor, 4)
    with app.app_context():
        original = db.session.get(MediaAsset, a)
        copy = MediaAsset(
            filename="copy",
            mime_type="image/webp",
            storage_key=f"legacy/{secrets.token_hex(4)}.webp",
            checksum=original.checksum,
            status="archived",
            visibility="public",
        )
        db.session.add(copy)
        db.session.commit()
        before = db.session.scalar(select(db.func.count()).select_from(MediaAsset))
    res = editor.get("/api/v1/admin/media/duplicates")
    assert res.status_code == 200
    groups = res.get_json()["data"]["groups"]
    assert any(g["reason"] == "identical file" and len(g["items"]) == 2 for g in groups)
    assert res.get_json()["data"]["unused_active"] >= 1
    with app.app_context():
        assert db.session.scalar(select(db.func.count()).select_from(MediaAsset)) == before


def test_calendar_lists_scheduled_and_published_items(seeded, as_role):
    editor = as_role("editor")
    with seeded.app_context():
        article = db.session.scalar(select(Article))
        article.status = "scheduled"
        article.published_at = datetime.now(UTC) + timedelta(days=2)
        db.session.commit()
        article_id = article.id
    res = editor.get("/api/v1/admin/studio/calendar")
    assert res.status_code == 200
    items = res.get_json()["data"]["items"]
    assert any(i["id"] == article_id and i["status"] == "scheduled" for i in items)
    assert editor.get("/api/v1/admin/studio/calendar?from=bad").status_code == 400
