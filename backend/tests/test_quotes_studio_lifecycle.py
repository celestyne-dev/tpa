"""Quotes Studio final corrections: editorial approval, public visibility, the lifecycle of
generated graphics, the background image worker and large batches.

All content is fictional and written for these tests.
"""

from __future__ import annotations

import io
import json
import time
import zipfile
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.extensions import db
from app.models import (
    Article,
    MediaAsset,
    Quote,
    QuoteImage,
    QuoteImageJob,
    QuoteImageJobItem,
)
from app.services.quotes import terms as quote_terms
from app.services.quotes.images import jobs, render
from app.services.quotes.images import rights as graphic_rights
from app.storage import get_storage

from .test_admin_content import _image_id
from .test_quotes_studio import ARTICLES, PUB, QS, _commit, _create, _preview, _published

SMALL = ["custom-320x400", "custom-400x400", "custom-480x320"]


@pytest.fixture()
def editor(seeded, as_role, app):
    with app.app_context():
        quote_terms.ensure_defaults()
        db.session.commit()
    return as_role("administrator")


@pytest.fixture()
def writer(as_role, editor):  # editor first: it seeds the taxonomy
    """Can edit any quote but not approve (the "Content Editor" template role)."""
    return as_role("content_editor", email="writer@example.org")


def _public(client_or_api, slug):
    return client_or_api.get(f"{PUB}/quotes/{slug}")


def _search(api, q):
    data = api.get(f"{PUB}/search?q={q}").get_json()["data"]
    items = data["items"] if isinstance(data, dict) else data
    return [i["text"] for i in items]


def _slugs(api):
    return set(api.get(f"{PUB}/slugs").get_json()["data"])


def _collection(editor_api, app, quote_ids, title="Gentle words for testing"):
    res = editor_api.post(
        ARTICLES,
        {
            "content_type": "quotes",
            "title": title,
            "excerpt": "Fictional test collection.",
            "primary_topic_id": 1,
            "featured_image_id": _image_id(app),
            "body": [{"type": "quote_list", "items": [{"quote_id": i} for i in quote_ids]}],
        },
    )
    assert res.status_code == 201, res.get_json()
    coll = res.get_json()["data"]
    pub = editor_api.post(f"{ARTICLES}/{coll['id']}/publish", {})
    assert pub.status_code == 200, pub.get_json()
    return coll


def _collection_texts(api, slug):
    data = api.get(f"/api/v1/quotes/{slug}").get_json()["data"]["collection"]
    out = []
    for block in data["body"]:
        if block.get("type") == "quote_list":
            out += [i["text"] for i in block["items"]]
    return out


def _drain(app, **kw):
    with app.app_context():
        return jobs.run_worker(once=True, interval=0.01, log=lambda _m: None, **kw)["processed"]


def _job(api, quote_ids, **opts):
    res = api.post(
        f"{QS}/image-jobs",
        {
            "quote_ids": quote_ids,
            "sizes": ["custom-400x400"],
            "template": "preset:minimal_white",
            **opts,
        },
    )
    assert res.status_code == 201, res.get_json()
    return res.get_json()["data"]


# ---- 3. editorial approval and public visibility ------------------------------------------


def test_unapproved_edit_to_published_quote_stays_private_until_approved(
    editor, writer, client, app
):
    q = _published(editor, text="Kindness is a quiet kind of courage.")
    coll = _collection(editor, app, [q["id"]])
    res = writer.patch(
        f"{QS}/quotes/{q['id']}",
        {"text": "Kindness is a loud kind of courage.", "lock_version": q["lock_version"]},
    )
    assert res.status_code == 200, res.get_json()
    data = res.get_json()["data"]
    assert data["pending_changes"]["text"] == "Kindness is a loud kind of courage."
    assert data["text"] == "Kindness is a quiet kind of courage."  # live version kept
    assert data["status"] == "published" and data["approval_status"] == "approved"
    # The public sees only the approved version: permalink, search, collection.
    assert (
        _public(client, q["slug"])
        .get_json()["data"]["quote"]["text"]
        .startswith("Kindness is a quiet")
    )
    assert _search(client, "loud") == []
    assert _collection_texts(client, coll["slug"]) == ["Kindness is a quiet kind of courage."]
    # The writer can't approve their own proposal.
    assert writer.post(f"{QS}/quotes/{q['id']}/apply-changes", {}).status_code == 403
    # An approver applies it: now it is the live version.
    applied = editor.post(f"{QS}/quotes/{q['id']}/apply-changes", {}).get_json()["data"]
    assert applied["text"].startswith("Kindness is a loud") and not applied["pending_changes"]
    assert _search(client, "loud") == ["Kindness is a loud kind of courage."]
    assert _collection_texts(client, coll["slug"]) == ["Kindness is a loud kind of courage."]


def test_proposed_attribution_and_rights_changes_wait_and_can_be_discarded(editor, writer, client):
    q = _published(
        editor,
        text="Rivers keep their shape by moving.",
        content_type="attributed",
        author_name="Ada Fictional",
        author_designation="original",
        verification_status="verified",
        rights_status="permission_granted",
        allow_downloads=True,
    )
    for change in (
        {"author_name": "Someone Else"},
        {"source_title": "An invented book"},
        {"rights_status": "public_domain_verified"},
        {"allow_social": True},  # widening use waits
    ):
        cur = editor.get(f"{QS}/quotes/{q['id']}").get_json()["data"]
        res = writer.patch(
            f"{QS}/quotes/{q['id']}", {**change, "lock_version": cur["lock_version"]}
        )
        assert res.status_code == 200, res.get_json()
        live = res.get_json()["data"]
        field = next(iter(change))
        assert live["pending_changes"][field] == change[field]
        assert live[field] != change[field]
    page = _public(client, q["slug"]).get_json()["data"]["quote"]
    assert page["author"] == "Ada Fictional" and not page.get("source")
    # Narrowing use applies at once (it can only make the site safer).
    cur = editor.get(f"{QS}/quotes/{q['id']}").get_json()["data"]
    res = writer.patch(
        f"{QS}/quotes/{q['id']}", {"allow_downloads": False, "lock_version": cur["lock_version"]}
    ).get_json()["data"]
    assert res["allow_downloads"] is False
    # Discard: nothing proposed remains, live version untouched.
    gone = editor.post(f"{QS}/quotes/{q['id']}/discard-changes", {}).get_json()["data"]
    assert gone["pending_changes"] is None and gone["author_name"] == "Ada Fictional"


def test_request_changes_on_a_proposal_keeps_live_version(editor, writer, client):
    q = _published(editor, text="A slow morning is still a morning.")
    writer.patch(
        f"{QS}/quotes/{q['id']}",
        {"text": "A slow morning is a wasted morning.", "lock_version": q["lock_version"]},
    )
    res = editor.post(f"{QS}/quotes/{q['id']}/request-changes", {"note": "Keep it kind."})
    data = res.get_json()["data"]
    assert data["status"] == "published" and data["pending_changes"]
    assert _public(client, q["slug"]).status_code == 200
    assert _search(client, "wasted") == []


def test_withdrawn_approval_archive_and_unpublish_leave_every_public_surface(editor, client, app):
    keep = _published(editor, text="Rest is part of the work.", daily_eligible=True)
    out = _published(editor, text="Tidy one drawer today.", daily_eligible=True)
    gone = _published(editor, text="Your pace is allowed.", daily_eligible=True)
    coll = _collection(editor, app, [keep["id"], out["id"], gone["id"]])
    with app.app_context():
        from app.services.quotes.daily import today

        day = today().isoformat()
    res = editor.put(
        f"{QS}/daily/entry",
        {"day": day, "kind": "quote", "quote_id": out["id"], "allow_repeat": True},
    )
    assert res.status_code == 200, res.get_json()
    assert (
        client.get(f"{PUB}/daily").get_json()["data"]["quote"]["text"] == "Tidy one drawer today."
    )
    # Approval withdrawn from a live quote: it leaves the site at once.
    res = editor.post(f"{QS}/quotes/{out['id']}/request-changes", {"note": "Recheck"})
    assert res.get_json()["data"]["status"] == "draft"
    editor.post(f"{QS}/quotes/{gone['id']}/archive", {})
    for slug in (out["slug"], gone["slug"]):
        assert _public(client, slug).status_code == 404
        assert slug not in _slugs(client)
    assert _collection_texts(client, coll["slug"]) == ["Rest is part of the work."]
    assert _search(client, "drawer") == [] and _search(client, "pace") == []
    daily = client.get(f"{PUB}/daily").get_json()["data"]["quote"]
    assert daily is None or daily["text"] != "Tidy one drawer today."
    hub = json.dumps(client.get(f"{PUB}/home/quotes").get_json())
    assert "Tidy one drawer" not in hub and "Your pace is allowed" not in hub
    sitemap = client.get("/sitemap.xml").get_data(as_text=True)
    assert out["slug"] not in sitemap and gone["slug"] not in sitemap
    # The collection says why it can't be republished with those quotes.
    with app.app_context():
        from app.services.quotes.collections import unpublished_references

        problems = unpublished_references(db.session.get(Article, coll["id"]))
    assert len(problems) == 2


def test_inconsistent_state_is_never_public(editor, client, app):
    """Defence in depth: a published row without approval (or an unreviewed third-party
    quote) is hidden by the single live condition, whatever produced it."""
    q = _published(editor, text="Small light, still light.")
    with app.app_context():
        db.session.get(Quote, q["id"]).approval_status = "pending"
        db.session.commit()
    assert _public(client, q["slug"]).status_code == 404
    assert _search(client, "light") == []
    with app.app_context():
        row = db.session.get(Quote, q["id"])
        row.approval_status = "approved"
        row.author_designation, row.verification_status = "attributed", "unverified"
        row.author_name = "Bea Invented"
        db.session.commit()
    assert _public(client, q["slug"]).status_code == 404


def test_scheduled_content_is_checked_again_and_publishes_the_approved_version(
    editor, writer, app, client
):
    q = _create(editor, text="Plant something you won't see bloom.")
    editor.post(f"{QS}/quotes/{q['id']}/approve", {})
    later = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    sched = editor.post(f"{QS}/quotes/{q['id']}/publish", {"publish_at": later}).get_json()["data"]
    writer.patch(
        f"{QS}/quotes/{q['id']}",
        {"text": "Plant nothing at all.", "lock_version": sched["lock_version"]},
    )
    from app.services.quotes.library import publish_due

    with app.app_context():
        db.session.get(Quote, q["id"]).published_at = datetime.now(UTC) - timedelta(minutes=1)
        assert publish_due() == [q["id"]]
        db.session.commit()
        row = db.session.get(Quote, q["id"])
        assert row.text.startswith("Plant something") and row.pending_changes
    # A scheduled quote whose approval was withdrawn never goes live.
    q2 = _create(editor, text="Ask for help early.")
    editor.post(f"{QS}/quotes/{q2['id']}/approve", {})
    editor.post(f"{QS}/quotes/{q2['id']}/publish", {"publish_at": later})
    with app.app_context():
        row = db.session.get(Quote, q2["id"])
        row.approval_status = "changes_requested"
        row.published_at = datetime.now(UTC) - timedelta(minutes=1)
        db.session.commit()
        assert publish_due() == []
        db.session.commit()
    assert _public(client, q2["slug"]).status_code == 404


def test_approver_marking_attribution_unverified_withdraws_quote(editor, client):
    q = _published(
        editor,
        text="The tide teaches patience.",
        content_type="attributed",
        author_name="Cal Imaginary",
        author_designation="attributed",
        verification_status="verified",
        rights_status="attribution_required",
    )
    res = editor.patch(
        f"{QS}/quotes/{q['id']}",
        {"verification_status": "unverified", "lock_version": q["lock_version"]},
    ).get_json()["data"]
    assert res["status"] == "draft"
    assert _public(client, q["slug"]).status_code == 404


# ---- 4. rights lifecycle of generated graphics ----------------------------------------------


def _graphic(editor, app, text="Begin where your feet are.", **quote_fields):
    fields = {"allow_downloads": True, **quote_fields}
    q = _published(editor, text=text, **fields)
    job = _job(editor, [q["id"]], save_to_library=True)
    assert _drain(app) == 1
    with app.app_context():
        qi = db.session.scalar(select(QuoteImage).where(QuoteImage.quote_id == q["id"]))
        asset = qi.media_asset
        keys = [v.storage_key for v in asset.variants]
        return q, job, qi.id, asset.id, keys


def _media_status(client, keys):
    return {client.get(f"/media/{k}").status_code for k in keys}


def _asset(app, asset_id):
    with app.app_context():
        a = db.session.get(MediaAsset, asset_id)
        return a.visibility, a.status


def test_revoked_rights_withhold_graphic_and_restored_rights_reinstate_it(editor, app, client):
    q, job, _qi, asset_id, keys = _graphic(editor, app, text="Begin where your feet are.")
    assert _media_status(client, keys) == {200}
    assert _asset(app, asset_id) == ("public", "active")
    card = _public(client, q["slug"]).get_json()["data"]["quote"]
    assert card.get("image")  # shown on the live quote page
    cur = editor.get(f"{QS}/quotes/{q['id']}").get_json()["data"]
    editor.patch(
        f"{QS}/quotes/{q['id']}",
        {"rights_status": "restricted", "lock_version": cur["lock_version"]},
    )
    # Direct URLs stop working; the files are kept privately; the asset is never deleted.
    assert _media_status(client, keys) == {404}
    assert _asset(app, asset_id) == ("private", "active")
    with app.app_context():
        assert all(get_storage().exists(k, public=False) for k in keys)
    detail = editor.get(f"{QS}/image-jobs/{job['id']}").get_json()["data"]
    assert detail["items"][0]["withheld"] and detail["items"][0]["url"] is None
    item_id = detail["items"][0]["id"]
    assert editor.get(f"{QS}/image-jobs/{job['id']}/items/{item_id}/file").status_code == 400
    archive = zipfile.ZipFile(
        io.BytesIO(editor.get(f"{QS}/image-jobs/{job['id']}/download.zip").data)
    )
    assert archive.namelist() == ["manifest.csv"]
    assert "withheld" in archive.read("manifest.csv").decode()
    public_card = _public(client, q["slug"]).get_json()["data"]["quote"]
    assert not public_card.get("download_url") and not public_card.get("image")
    # Rights restored: the Studio reinstates the graphic it withheld.
    cur = editor.get(f"{QS}/quotes/{q['id']}").get_json()["data"]
    editor.patch(
        f"{QS}/quotes/{q['id']}",
        {"rights_status": "tpa_original", "lock_version": cur["lock_version"]},
    )
    assert _media_status(client, keys) == {200}
    assert _asset(app, asset_id) == ("public", "active")


@pytest.mark.parametrize("how", ["withdraw", "archive", "unpublish"])
def test_withdrawn_archived_or_unpublished_quote_withholds_graphic(editor, app, client, how):
    q, _job, _qi, asset_id, keys = _graphic(editor, app, text=f"Breathe, then decide ({how}).")
    action = {"withdraw": "request-changes", "archive": "archive", "unpublish": "unpublish"}[how]
    assert editor.post(f"{QS}/quotes/{q['id']}/{action}", {}).status_code == 200
    assert _media_status(client, keys) == {404}
    assert _asset(app, asset_id)[0] == "private"


def test_disputed_attribution_stays_labelled_on_site_but_graphics_are_withheld(editor, app, client):
    q, _job, _qi, asset_id, keys = _graphic(
        editor,
        app,
        text="Courage grows in small rooms.",
        content_type="attributed",
        author_name="Dee Madeup",
        author_designation="attributed",
        verification_status="verified",
        rights_status="attribution_required",
    )
    assert _media_status(client, keys) == {200}
    cur = editor.get(f"{QS}/quotes/{q['id']}").get_json()["data"]
    res = editor.patch(
        f"{QS}/quotes/{q['id']}",
        {
            "verification_status": "disputed",
            "author_designation": "disputed",
            "lock_version": cur["lock_version"],
        },
    ).get_json()["data"]
    assert res["status"] == "published"
    page = _public(client, q["slug"]).get_json()["data"]["quote"]
    assert "Often attributed" in page["attribution"] and not page.get("download_url")
    assert _media_status(client, keys) == {404}
    # And no new graphics for it.
    refused = editor.post(f"{QS}/image-jobs", {"quote_ids": [q["id"]]})
    assert refused.status_code == 400


def test_shared_graphic_used_by_unrelated_content_is_never_withheld_or_deleted(editor, app, client):
    q, _job, _qi, asset_id, keys = _graphic(editor, app, text="Water the roots, not the worry.")
    res = editor.post(
        ARTICLES,
        {
            "content_type": "article",
            "title": "An unrelated fictional article",
            "excerpt": "Uses the same image.",
            "primary_topic_id": 1,
            "featured_image_id": asset_id,
            "body": [{"type": "paragraph", "text": "Fictional."}],
        },
    )
    assert res.status_code == 201, res.get_json()
    editor.post(f"{QS}/quotes/{q['id']}/archive", {})
    assert _media_status(client, keys) == {200}  # the article still needs it
    assert _asset(app, asset_id) == ("public", "active")
    with app.app_context():
        shared = graphic_rights.shared_public_graphics()
        assert [s["media_id"] for s in shared] == [asset_id]
    report = editor.get(f"{QS}/quality").get_json()["data"]
    assert report["checks"]["shared_graphics"]["count"] == 1


def test_restricted_content_cannot_be_rendered_and_rights_change_mid_queue_skips(editor, app):
    restricted = _published(editor, text="Hold the door for someone.", rights_status="restricted")
    assert editor.post(f"{QS}/image-jobs", {"quote_ids": [restricted["id"]]}).status_code == 400
    q = _published(editor, text="Notice one good thing.", allow_downloads=True)
    job = _job(editor, [q["id"]])
    cur = editor.get(f"{QS}/quotes/{q['id']}").get_json()["data"]
    editor.patch(
        f"{QS}/quotes/{q['id']}", {"allow_downloads": False, "lock_version": cur["lock_version"]}
    )
    _drain(app)
    detail = editor.get(f"{QS}/image-jobs/{job['id']}").get_json()["data"]
    assert detail["items"][0]["status"] == "skipped" and "rights" in detail["items"][0]["error"]
    with app.app_context():
        assert not get_storage().exists(
            f"quote-images/job-{job['id']}/{detail['items'][0]['id']}-custom-400x400.png",
            public=False,
        )


def test_reconcile_catches_changes_made_outside_the_workflow(editor, app, client):
    q, _job, _qi, asset_id, keys = _graphic(editor, app, text="Make tea, then make plans.")
    with app.app_context():
        db.session.get(Quote, q["id"]).allow_downloads = False  # e.g. a direct data fix
        db.session.commit()
        assert graphic_rights.reconcile()["withheld"] == 1
    assert _media_status(client, keys) == {404}


# ---- 1. background worker -------------------------------------------------------------------


def _items(app, job_id):
    with app.app_context():
        return list(
            db.session.scalars(
                select(QuoteImageJobItem)
                .where(QuoteImageJobItem.job_id == job_id)
                .order_by(QuoteImageJobItem.id)
            )
        )


def test_concurrent_workers_never_render_the_same_item(editor, app):
    ids = [
        _published(editor, text=f"Concurrent kindness {n}.", allow_downloads=True)["id"]
        for n in range(3)
    ]
    job = _job(editor, ids, sizes=SMALL[:2])
    with app.app_context():
        claimed = []
        for w in ("worker-a", "worker-b", "worker-a", "worker-b", "worker-a", "worker-b"):
            item = jobs.claim(w)
            claimed.append(item.id)
        assert len(set(claimed)) == 6 and jobs.claim("worker-c") is None
        # A stale claim attempt (the race loser) changes nothing.
        from sqlalchemy import update

        won = db.session.execute(
            update(QuoteImageJobItem)
            .where(QuoteImageJobItem.id == claimed[0], QuoteImageJobItem.status == "pending")
            .values(status="processing", lease_owner="worker-z")
        ).rowcount
        assert won == 0
        db.session.rollback()
        # Expire the leases (as if both workers died) and let one worker finish everything.
        for item in db.session.scalars(select(QuoteImageJobItem)):
            item.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.session.commit()
        assert jobs.recover_expired() == 6
    assert _drain(app) == 6
    items = _items(app, job["id"])
    assert {i.status for i in items} == {"done"} and all(i.attempts == 2 for i in items)
    with app.app_context():
        assert db.session.get(QuoteImageJob, job["id"]).status == "completed"


def test_worker_crash_recovery_and_attempt_limit(editor, app):
    q = _published(editor, text="Recover gently.", allow_downloads=True)
    job = _job(editor, [q["id"]])
    with app.app_context():
        for _ in range(jobs.MAX_ATTEMPTS):
            item = jobs.claim("crashy")
            assert item is not None
            item.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
            db.session.commit()
            jobs.recover_expired()
            db.session.get(QuoteImageJobItem, item.id).next_attempt_at = None
            db.session.commit()
        item = _items(app, job["id"])[0]
    assert item.status == "failed" and "worker stopped" in item.error
    retry = editor.post(f"{QS}/image-jobs/{job['id']}/retry", {}).get_json()["data"]
    assert retry["status"] == "running"
    assert _drain(app) == 1
    assert _items(app, job["id"])[0].status == "done"


def test_cancel_while_rendering_discards_the_output(editor, app, monkeypatch):
    q = _published(editor, text="Stop when you need to.", allow_downloads=True)
    job = _job(editor, [q["id"]], sizes=SMALL[:2])
    real = render.render

    def cancel_midway(*a, **k):
        result = real(*a, **k)
        with app.test_request_context():
            j = db.session.get(QuoteImageJob, job["id"])
            j.status = "cancelled"
            db.session.commit()
        return result

    monkeypatch.setattr(render, "render", cancel_midway)
    with app.app_context():
        assert jobs.process_one("w1") is True
    statuses = [i.status for i in _items(app, job["id"])]
    assert "cancelled" in statuses and "done" not in statuses
    with app.app_context():
        assert db.session.get(QuoteImageJob, job["id"]).bytes_written == 0


def test_cancel_api_stops_new_items(editor, app):
    q = _published(editor, text="Pause is a choice.", allow_downloads=True)
    job = _job(editor, [q["id"]], sizes=SMALL)
    res = editor.post(f"{QS}/image-jobs/{job['id']}/cancel", {}).get_json()["data"]
    assert res["status"] == "cancelled" and res["cancelled"] == 3
    assert _drain(app) == 0


def test_render_timeout_and_errors_retry_with_backoff_then_fail(editor, app, monkeypatch):
    q = _published(editor, text="Time is kind to the patient.", allow_downloads=True)
    job = _job(editor, [q["id"]])

    def slow(*_a, **_k):
        raise jobs.ItemTimeout()

    monkeypatch.setattr(render, "render", slow)
    with app.app_context():
        assert jobs.process_one("w1")
        item = db.session.get(QuoteImageJobItem, _items(app, job["id"])[0].id)
        assert item.status == "pending" and item.next_attempt_at > datetime.now(UTC)
        assert jobs.claim("w1") is None  # backing off
        for _ in range(jobs.MAX_ATTEMPTS - 1):
            db.session.get(QuoteImageJobItem, item.id).next_attempt_at = None
            db.session.commit()
            jobs.process_one("w1")
        item = db.session.get(QuoteImageJobItem, item.id)
        assert item.status == "failed" and "took too long" in item.error


def test_time_limit_interrupts_a_slow_render():
    with pytest.raises(jobs.ItemTimeout), jobs._time_limit(1):
        time.sleep(3)


def test_quota_and_disk_space_are_checked_before_each_write_and_job_resumes(
    editor, app, monkeypatch
):
    ids = [
        _published(editor, text=f"Enough is enough {n}.", allow_downloads=True)["id"]
        for n in range(3)
    ]
    job = _job(editor, ids)
    with app.app_context():
        assert jobs.process_one("w1")
        first = db.session.get(QuoteImageJob, job["id"]).bytes_written
        assert first > 0
        # Quota set to exactly what is used: the next write would exceed it.
        app.config["QUOTE_IMAGE_STORAGE_MB"] = 1
        monkeypatch.setattr(jobs, "quota_bytes", lambda: first)
        assert jobs.process_one("w1")
        j = db.session.get(QuoteImageJob, job["id"])
        assert j.status == "paused" and "quota" in j.error and j.done == 1
        assert jobs.claim("w1") is None  # paused jobs are not worked on
    res = editor.post(f"{QS}/image-jobs/{job['id']}/resume", {})
    assert res.status_code == 400  # still full
    monkeypatch.setattr(jobs, "quota_bytes", lambda: 1024 * 1024 * 1024)
    app.config["QUOTE_IMAGE_MIN_FREE_MB"] = 1
    monkeypatch.setattr(jobs, "_free_bytes", lambda: 10)  # now the disk is nearly full
    assert editor.post(f"{QS}/image-jobs/{job['id']}/resume", {}).status_code == 400
    monkeypatch.setattr(jobs, "_free_bytes", lambda: 50 * 1024**3)
    assert editor.post(f"{QS}/image-jobs/{job['id']}/resume", {}).status_code == 200
    assert _drain(app) == 2
    final = editor.get(f"{QS}/image-jobs/{job['id']}").get_json()["data"]
    assert final["status"] == "completed" and final["done"] == 3


def test_prune_deletes_expired_job_files_but_keeps_media_assets(editor, app):
    q, job, _qi, asset_id, _keys = _graphic(editor, app, text="Let old things go.")
    detail = editor.get(f"{QS}/image-jobs/{job['id']}").get_json()["data"]
    key = f"quote-images/job-{job['id']}/{detail['items'][0]['id']}-custom-400x400.png"
    with app.app_context():
        assert get_storage().exists(key, public=False)
        db.session.get(QuoteImageJob, job["id"]).finished_at = datetime.now(UTC) - timedelta(
            days=30
        )
        db.session.commit()
        assert jobs.prune() == 1
        assert not get_storage().exists(key, public=False)
        assert db.session.get(MediaAsset, asset_id) is not None


def test_worker_refuses_to_start_without_writable_storage(app, monkeypatch):
    with app.app_context():
        assert jobs.check_writable() == []
        storage = get_storage()

        def broken(*_a, **_k):
            raise PermissionError("read-only")

        monkeypatch.setattr(storage, "save", broken)
        problems = jobs.check_writable()
        assert len(problems) == 2 and "not writable" in problems[0]


def test_worker_status_and_heartbeat(editor, app):
    with app.app_context():
        jobs.beat("host:1")
        status = jobs.worker_status()
        assert status["alive"] and status["state"] == "running"
        jobs.beat("host:1", "stopped")
        assert not jobs.worker_status()["alive"]


# ---- 5. large batches -----------------------------------------------------------------------

OPENERS = [
    "Today",
    "This morning",
    "Right now",
    "This week",
    "Tonight",
    "Slowly",
    "Gently",
    "Quietly",
    "Again",
    "Bravely",
    "Softly",
    "Steadily",
    "Honestly",
    "Calmly",
    "Patiently",
]
VERBS = [
    "I choose",
    "I make room for",
    "I practise",
    "I welcome",
    "I return to",
    "I notice",
    "I protect",
    "I offer myself",
    "I grow",
    "I keep",
    "I trust",
    "I begin with",
    "I carry",
    "I celebrate",
    "I honour",
    "I allow",
    "I build",
    "I hold",
    "I find",
    "I give",
    "I learn",
    "I rest in",
    "I share",
    "I water",
    "I follow",
]
NOUNS = [
    "small courage",
    "kind words",
    "slow progress",
    "honest rest",
    "brave questions",
    "steady hope",
    "gentle limits",
    "clear mornings",
    "patient effort",
    "quiet joy",
    "simple gratitude",
    "warm patience",
    "fresh starts",
    "careful listening",
    "open hands",
]


def _fictional_quotes(n):
    out = []
    for i in range(n):
        o = OPENERS[i % len(OPENERS)]
        v = VERBS[(i // len(OPENERS)) % len(VERBS)]
        w = NOUNS[(i * 7) % len(NOUNS)]
        out.append(f"{o}, {v} {w} (no. {i + 1}).")
    return out


def test_import_365_original_quotes_then_bulk_multi_size_job(editor, app, client):
    texts = _fictional_quotes(365)
    assert len(set(texts)) == 365
    # Two rows repeat earlier rows, and one row already exists in the library.
    _published(editor, text=texts[10], allow_downloads=True)
    rows = ["text,content_type,author,categories,allow_downloads,external_id"]
    for i, t in enumerate(texts + [texts[0], texts[1]]):
        rows.append(f'"{t}",tpa_original,Think Positive Always,hope,true,fx-2027-{i:03d}')
    started = time.monotonic()
    job = _preview(editor, "year.csv", "\n".join(rows).encode())
    preview_seconds = time.monotonic() - started
    counts = job["preview"]["counts"]
    assert counts["items"] == 367 and counts["with_errors"] == 0
    warnings = json.dumps(job["preview"]["items"])
    assert warnings.count("already in the library") == 1
    assert warnings.count("of this file; only one record is used") == 2
    done = _commit(editor, job["id"])
    created = [r for r in done["records"] if r["type"] == "quote"]
    assert len(created) == 364  # 365 - the one already in the library; file repeats reused
    with app.app_context():
        assert db.session.query(Quote).count() == 365
        assert all(len(q.text) == len(texts[0]) or q.text in texts for q in db.session.query(Quote))
    # Publish 199 of the drafts in bulk, plus the one already live.
    ids = sorted(r["id"] for r in created)[:199]
    for action in ("approve", "publish"):
        res = editor.post(f"{QS}/quotes/bulk", {"action": action, "ids": ids}).get_json()["data"]
        assert all(r["ok"] for r in res["results"]), res["results"][:3]
    with app.app_context():
        live_ids = ids + [db.session.scalar(select(Quote.id).where(Quote.text == texts[10]))]
    # Over the per-job limit: refused with a clear message.
    too_many = editor.post(
        f"{QS}/image-jobs", {"quote_ids": live_ids + [created[-1]["id"]], "sizes": SMALL}
    )
    assert too_many.status_code == 400
    job = _job(editor, live_ids, sizes=SMALL)  # 200 quotes × 3 sizes = 600 images
    assert job["total"] == 600
    # Progress is reported accurately while the worker runs (in two sittings: a restart).
    _drain(app, max_items=250)
    mid = editor.get(f"{QS}/image-jobs/{job['id']}").get_json()["data"]
    assert mid["done"] + mid["failed"] == 250 and mid["progress"] == round(250 / 6)
    assert mid["status"] == "running"
    # The public site stays responsive while images are being generated.
    t0 = time.monotonic()
    assert client.get(f"{PUB}/home/quotes").status_code == 200
    assert time.monotonic() - t0 < 2.0
    _drain(app)
    final = editor.get(f"{QS}/image-jobs/{job['id']}").get_json()["data"]
    assert final["done"] + final["failed"] == 600 and final["status"] in ("completed", "partial")
    failed = [i for i in final["items"] if i["status"] == "failed"]
    # Text never silently truncated: anything that doesn't fit fails with a reason.
    assert all("fit" in i["error"].lower() for i in failed)
    zdata = editor.get(f"{QS}/image-jobs/{job['id']}/download.zip").data
    archive = zipfile.ZipFile(io.BytesIO(zdata))
    names = archive.namelist()
    assert len(names) == final["done"] + 1 and len(set(names)) == len(names)
    assert all(".." not in n and not n.startswith("/") for n in names)
    assert archive.testzip() is None
    manifest = archive.read("manifest.csv").decode().splitlines()
    assert len(manifest) == final["done"] + 1
    print(f"\n365-row preview took {preview_seconds:.1f}s; 600-item job: {final['done']} done")
