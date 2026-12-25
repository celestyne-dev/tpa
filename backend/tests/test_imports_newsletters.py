"""Publishing Studio: newsletter edition imports (draft campaigns; never sent)."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select

from app.extensions import db
from app.models import Campaign, EmailMessage, Subscriber, SubscriberEvent


def _preview(api, text, filename="edition.md"):
    return api.post(
        "/api/v1/admin/imports/preview",
        json={"kind": "newsletter", "text": text, "filename": filename},
    )


def _commit(api, job_id, **body):
    return api.post(f"/api/v1/admin/imports/{job_id}/commit", json=body)


@pytest.fixture()
def writer(app, as_role):
    return as_role("administrator")


def _template(api):
    res = api.get("/api/v1/admin/imports/templates/newsletter-example.md")
    assert res.status_code == 200
    return res.get_data(as_text=True)


def _count(app, model):
    with app.app_context():
        return db.session.scalar(select(func.count()).select_from(model))


def test_newsletter_edition_imports_as_a_draft_that_is_never_sent(app, writer):
    subscribers, events = _count(app, Subscriber), _count(app, SubscriberEvent)
    job = _preview(writer, _template(writer)).get_json()["data"]
    item = job["preview"]["items"][0]
    assert item["errors"] == [], item["errors"]
    assert item["summary"]["sends"] == "never (draft only)"
    res = _commit(writer, job["id"])
    assert res.status_code == 200, res.get_json()
    with app.app_context():
        campaign = db.session.scalar(select(Campaign))
        assert campaign.status == "draft"
        assert campaign.scheduled_at is None and campaign.queued_at is None
        assert campaign.approved_at is None
        assert campaign.subject == "Starting again, one small step at a time"
        assert campaign.preheader.startswith("Three ideas")
        types = [b["type"] for b in campaign.blocks]
        assert types[:3] == ["paragraph", "paragraph", "heading"]
        assert "quote" in types and types[-1] == "paragraph"
        assert campaign.ctas == [{"label": "Read this week's article", "href": "/articles"}]
    assert _count(app, EmailMessage) == 0  # nothing queued or sent
    assert _count(app, Subscriber) == subscribers and _count(app, SubscriberEvent) == events


def test_status_and_schedule_fields_are_ignored(app, writer):
    text = _template(writer).replace(
        "schema: tpa.newsletter/1", "schema: tpa.newsletter/1\nstatus: sent\nsend_at: 2027-01-01"
    )
    item = _preview(writer, text).get_json()["data"]["preview"]["items"][0]
    warnings = " ".join(item["warnings"])
    assert "status was ignored" in warnings and "send_at was ignored" in warnings


@pytest.mark.parametrize(
    "body, message",
    [
        ("| a | b |\n| --- | --- |\n| 1 | 2 |", "can't be used in email"),
        ("<p>html</p>", "raw HTML is not allowed"),
        ("[x](javascript:alert(1))", "javascript"),
    ],
)
def test_unsupported_or_unsafe_newsletter_content(app, writer, body, message):
    text = f"---\ntitle: Bad edition\nsubject: Hi\n---\n\n{body}\n"
    job = _preview(writer, text).get_json()["data"]
    errors = " ".join(job["preview"]["items"][0]["errors"])
    assert message in errors, errors
    assert _commit(writer, job["id"]).status_code == 400
    assert _count(app, Campaign) == 0


def test_undo_removes_the_unchanged_draft_only(app, writer):
    job = _preview(writer, _template(writer)).get_json()["data"]
    campaign_id = _commit(writer, job["id"]).get_json()["data"]["records"][0]["id"]
    with app.app_context():
        db.session.get(Campaign, campaign_id).lock_version += 1
        db.session.commit()
    assert writer.post(f"/api/v1/admin/imports/{job['id']}/undo").status_code == 409
    with app.app_context():
        db.session.get(Campaign, campaign_id).lock_version -= 1
        db.session.commit()
    assert writer.post(f"/api/v1/admin/imports/{job['id']}/undo").status_code == 200
    assert _count(app, Campaign) == 0


def test_newsletter_imports_need_newsletter_permissions(app, as_role):
    editor = as_role("editor")
    assert _preview(editor, "---\ntitle: x\n---\n\nHi").status_code == 403
