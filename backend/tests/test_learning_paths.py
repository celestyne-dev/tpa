"""Learning paths: admin, public pages, derived learner progress, import/export and undo."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.extensions import db
from app.models import (
    AuditLog,
    Course,
    CourseEnrollment,
    Customer,
    LearningPath,
    LearningPathEnrollment,
    LessonProgress,
)

from .test_courses_admin import COURSES, add_lesson, add_module, create_course
from .test_courses_learning import _verified

PATHS = "/api/v1/admin/learning-paths"
IMPORTS = "/api/v1/admin/imports"


def _course(api, title, publish=True, **extra):
    course = create_course(api, title, **extra)
    module = add_module(api, course["id"])
    add_lesson(api, course["id"], module["id"], f"{title} lesson")
    if publish:
        assert api.post(f"{COURSES}/{course['id']}/publish", {}).status_code == 200
    return course


def _path(api, items, **extra):
    res = api.post(
        PATHS,
        {
            "title": "Calm Path",
            "summary": "Three steps to calm.",
            "objectives": ["Pause"],
            "items": items,
            **extra,
        },
    )
    assert res.status_code == 201, res.get_json()
    return res.get_json()["data"]


@pytest.fixture()
def editor(as_role):
    return as_role("administrator")


@pytest.fixture()
def three(seeded, editor):
    a = _course(editor, "Calm One")
    b = _course(editor, "Calm Two", format="masterclass")
    c = _course(editor, "Calm Three", format="challenge")
    return a, b, c


def test_create_order_duplicates_stages_and_publish(seeded, editor, three):
    a, b, c = three
    stages = [{"title": "Foundations"}, {"key": "practice", "title": "Practice"}]
    path = _path(
        editor,
        [
            {"course_id": b["id"], "stage_key": "foundations"},
            {"course_id": a["id"], "required": False},
        ],
        stages=stages,
    )
    assert [i["course"]["slug"] for i in path["items"]] == ["calm-two", "calm-one"]
    assert path["items"][0]["stage_key"] == "foundations" and path["status"] == "draft"
    # Duplicate references are refused.
    dup = editor.patch(
        f"{PATHS}/{path['id']}", {"items": [{"course_id": a["id"]}, {"course_id": a["id"]}]}
    )
    assert dup.status_code == 400 and "already in this path" in str(dup.get_json())
    # Reorder: positions follow the list; the original courses are untouched.
    res = editor.patch(
        f"{PATHS}/{path['id']}",
        {
            "items": [{"course_id": a["id"]}, {"course_id": c["id"]}, {"course_id": b["id"]}],
            "lock_version": path["lock_version"],
        },
    )
    assert res.status_code == 200, res.get_json()
    data = res.get_json()["data"]
    assert [i["course"]["slug"] for i in data["items"]] == ["calm-one", "calm-three", "calm-two"]
    # Stale lock version is a conflict.
    assert (
        editor.patch(f"{PATHS}/{path['id']}", {"title": "X", "lock_version": 1}).status_code == 409
    )
    assert editor.post(f"{PATHS}/{path['id']}/publish", {}).status_code == 200
    with seeded.app_context():
        assert (
            db.session.scalar(select(Course).where(Course.slug == "calm-one")).status == "published"
        )
        actions = set(
            db.session.scalars(
                select(AuditLog.action).where(AuditLog.resource_type == "learning_path")
            )
        )
        assert {
            "learning_path.created",
            "learning_path.updated",
            "learning_path.published",
        } <= actions
    copy = editor.post(f"{PATHS}/{path['id']}/duplicate").get_json()["data"]
    assert (
        copy["status"] == "draft" and copy["slug"] == "calm-path-copy" and len(copy["items"]) == 3
    )


def test_readiness_scheduling_and_unpublished_programmes(seeded, editor, three):
    a, _b, _c = three
    draft = _course(editor, "Calm Draft", publish=False)
    path = _path(editor, [{"course_id": a["id"]}, {"course_id": draft["id"]}])
    res = editor.post(f"{PATHS}/{path['id']}/publish", {})
    assert res.status_code == 400 and "Calm Draft" in str(res.get_json())
    editor.patch(
        f"{PATHS}/{path['id']}",
        {"items": [{"course_id": a["id"]}, {"course_id": draft["id"], "required": False}]},
    )
    detail = editor.get(f"{PATHS}/{path['id']}").get_json()["data"]
    assert any("not published" in w for w in detail["items"][1]["warnings"])
    future = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    res = editor.post(f"{PATHS}/{path['id']}/publish", {"publish_at": future})
    assert res.get_json()["data"]["status"] == "scheduled"
    from app.services.learning_paths import publish_due

    with seeded.app_context():
        assert publish_due(datetime.now(UTC) + timedelta(days=3))["published"] == ["calm-path"]
        db.session.commit()
    public = seeded.test_client().get("/api/v1/learning-paths/calm-path").get_json()["data"]
    # The unpublished programme is not shown publicly (only counted as unavailable).
    assert [c["course"]["slug"] for c in public["curriculum"]] == ["calm-one"]
    assert public["unavailable_count"] == 1 and public["programme_count"] == 1
    sitemap = seeded.test_client().get("/api/v1/sitemap").get_json()["data"]
    paths = [e["path"] for e in (sitemap.get("entries") if isinstance(sitemap, dict) else sitemap)]
    assert "/learning-paths/calm-path" in paths and "/learning-paths" in paths
    # Placeholders block publication.
    other = _path(editor, [{"course_id": a["id"]}], title="Path for {{ audience }}")
    res = editor.post(f"{PATHS}/{other['id']}/publish", {})
    assert res.status_code == 400 and "placeholders" in str(res.get_json())


def test_permissions_are_enforced_on_the_backend(seeded, as_role, three):
    a, _b, _c = three
    analyst = as_role("analyst")
    assert analyst.post(PATHS, {"title": "Nope", "items": []}).status_code == 403
    anonymous = seeded.test_client()
    assert anonymous.get(PATHS).status_code == 401


def _complete(app, email, course_slug):
    with app.app_context():
        customer = db.session.scalar(select(Customer).where(Customer.email == email))
        course = db.session.scalar(select(Course).where(Course.slug == course_slug))
        db.session.add(
            CourseEnrollment(
                customer_id=customer.id,
                course_id=course.id,
                source="free",
                progress_percent=100,
                completed_at=datetime.now(UTC),
            )
        )
        db.session.commit()


def test_learner_progress_is_derived_and_grants_nothing(seeded, editor, three):
    a, b, c = three
    path = _path(
        editor,
        [{"course_id": a["id"]}, {"course_id": b["id"]}, {"course_id": c["id"], "required": False}],
        order_mode="sequential",
    )
    editor.post(f"{PATHS}/{path['id']}/publish", {})
    learner = _verified(seeded)
    url = "/api/v1/account/learning-paths/calm-path"
    before = learner.get(url).get_json()["data"]
    assert before["started"] is False and before["percent"] == 0
    assert [i["state"] for i in before["items"]] == ["not_started", "not_started", "not_started"]
    assert [i["locked"] for i in before["items"]] == [False, True, True]
    assert before["next"] == "calm-one"
    res = learner.post(url)
    assert res.status_code == 201
    with seeded.app_context():
        # Starting a path never enrols anyone in its programmes.
        assert db.session.scalar(select(db.func.count(CourseEnrollment.id))) == 0
        assert db.session.scalar(select(db.func.count(LearningPathEnrollment.id))) == 1
    _complete(seeded, "reader@example.com", "calm-one")
    mid = learner.get(url).get_json()["data"]
    assert mid["percent"] == 50 and mid["next"] == "calm-two" and mid["completed"] is False
    _complete(seeded, "reader@example.com", "calm-two")
    done = learner.get(url).get_json()["data"]
    # Optional programmes never block completion.
    assert done["percent"] == 100 and done["completed"] is True and done["completed_at"]
    mine = learner.get("/api/v1/account/learning-paths").get_json()["data"]
    assert mine[0]["slug"] == "calm-path" and mine[0]["completed"] is True
    with seeded.app_context():
        assert (
            db.session.scalar(select(db.func.count(LessonProgress.id))) == 0
        )  # no duplicate records


def test_removing_programmes_with_progress_needs_confirmation(seeded, editor, three):
    a, b, _c = three
    path = _path(editor, [{"course_id": a["id"]}, {"course_id": b["id"]}])
    editor.post(f"{PATHS}/{path['id']}/publish", {})
    learner = _verified(seeded)
    learner.post("/api/v1/account/learning-paths/calm-path")
    _complete(seeded, "reader@example.com", "calm-one")
    res = editor.patch(f"{PATHS}/{path['id']}", {"items": [{"course_id": b["id"]}]})
    assert (
        res.status_code == 409
        and res.get_json()["error"]["details"]["programmes"][0]["learners"] == 1
    )
    res = editor.patch(
        f"{PATHS}/{path['id']}", {"items": [{"course_id": b["id"]}], "confirm_remove": [a["id"]]}
    )
    assert res.status_code == 200
    with seeded.app_context():
        # The learner's course record is untouched; the path completion stays historical.
        assert db.session.scalar(
            select(CourseEnrollment).where(CourseEnrollment.course_id == a["id"])
        ).completed_at
    # A published path can't require an unpublished programme.
    draft = _course(editor, "Calm Hidden", publish=False)
    res = editor.patch(
        f"{PATHS}/{path['id']}", {"items": [{"course_id": b["id"]}, {"course_id": draft["id"]}]}
    )
    assert res.status_code == 400


def test_archived_required_programme_stops_counting_unless_completed(seeded, editor, three):
    a, b, _c = three
    path = _path(editor, [{"course_id": a["id"]}, {"course_id": b["id"]}])
    editor.post(f"{PATHS}/{path['id']}/publish", {})
    learner = _verified(seeded)
    _complete(seeded, "reader@example.com", "calm-one")
    editor.post(f"{COURSES}/{b['id']}/archive", {})
    data = learner.get("/api/v1/account/learning-paths/calm-path").get_json()["data"]
    assert data["items"][1]["state"] == "unavailable"
    assert data["required_total"] == 1 and data["percent"] == 100


def test_premium_programme_shows_purchase_without_granting_access(seeded, editor):
    from .test_commerce_catalogue import _create

    product = _create(
        editor, "Deep Calm Access", product_type="course", short_description="Access."
    )
    course = create_course(editor, "Deep Calm", access_type="premium", product_id=product["id"])
    free = _course(editor, "Calm Free")
    path = _path(
        editor, [{"course_id": free["id"]}, {"course_id": course["id"], "required": False}]
    )
    with seeded.app_context():
        db.session.get(Course, course["id"]).status = "published"
        db.session.commit()
    editor.post(f"{PATHS}/{path['id']}/publish", {})
    learner = _verified(seeded)
    learner.post("/api/v1/account/learning-paths/calm-path")
    data = learner.get("/api/v1/account/learning-paths/calm-path").get_json()["data"]
    assert data["items"][1]["state"] == "needs_access"
    assert data["items"][1]["course"]["access_type"] == "premium"
    assert learner.get("/api/v1/account/learning/deep-calm").status_code in (402, 403, 404, 409)


def test_import_preview_commit_undo_and_export_round_trip(seeded, editor, three):
    a, b, _c = three
    text = (
        "---\nschema: tpa.learning-path/1\ntitle: Imported Calm\nsummary: A path.\nstatus: published\n"
        "stages:\n  - key: start\n    title: Start\nprogrammes:\n"
        f"  - course: {a['slug']}\n    stage: start\n  - course: {b['slug']}\n    required: false\n"
        "---\n\nThe **full** description.\n"
    )
    res = editor.post(
        f"{IMPORTS}/preview", json={"kind": "learning_path", "text": text, "filename": "p.md"}
    )
    assert res.status_code in (200, 201), res.get_json()
    job = res.get_json()["data"]
    item = job["preview"]["items"][0]
    assert not item["errors"] and any("status was ignored" in w for w in item["warnings"])
    assert [p["slug"] for p in item["summary"]["programmes"]] == [a["slug"], b["slug"]]
    assert editor.post(f"{IMPORTS}/{job['id']}/commit", json={}).status_code == 200
    with seeded.app_context():
        path = db.session.scalar(select(LearningPath).where(LearningPath.slug == "imported-calm"))
        assert path.status == "draft" and len(path.items) == 2 and path.items[1].required is False
        assert db.session.scalar(select(db.func.count(CourseEnrollment.id))) == 0
        path_id = path.id
    exported = editor.get(f"{PATHS}/{path_id}/export")
    assert exported.status_code == 200 and b"tpa.learning-path/1" in exported.data
    again = editor.post(
        f"{IMPORTS}/preview",
        json={"kind": "learning_path", "text": exported.data.decode(), "filename": "e.md"},
    ).get_json()["data"]
    assert any(e.startswith("Slug") for e in again["preview"]["items"][0]["errors"])
    res = editor.post(
        f"{IMPORTS}/{again['id']}/commit", json={"items": [{"index": 0, "slug": "imported-calm-2"}]}
    )
    assert res.status_code == 200, res.get_json()
    with seeded.app_context():
        copy = db.session.scalar(select(LearningPath).where(LearningPath.slug == "imported-calm-2"))
        assert [i.course.slug for i in copy.items] == [a["slug"], b["slug"]]
        assert copy.stages == [{"key": "start", "title": "Start", "description": ""}]
    assert editor.post(f"{IMPORTS}/{job['id']}/undo", json={}).status_code == 200
    with seeded.app_context():
        assert (
            db.session.scalar(select(LearningPath).where(LearningPath.slug == "imported-calm"))
            is None
        )


def test_import_refuses_missing_and_duplicate_programmes(seeded, editor, three):
    a, _b, _c = three
    text = (
        "---\nschema: tpa.learning-path/1\ntitle: Broken\nsummary: x\nprogrammes:\n"
        f"  - course: {a['slug']}\n  - course: {a['slug']}\n  - course: does-not-exist\n---\n"
    )
    job = editor.post(
        f"{IMPORTS}/preview", json={"kind": "learning_path", "text": text, "filename": "b.md"}
    ).get_json()["data"]
    errors = " ".join(job["preview"]["items"][0]["errors"])
    assert "listed twice" in errors and "never create programmes" in errors
    assert editor.post(f"{IMPORTS}/{job['id']}/commit", json={}).status_code in (400, 409)
    with seeded.app_context():
        assert db.session.scalar(select(db.func.count(LearningPath.id))) == 0
        assert db.session.scalar(select(db.func.count(Course.id))) == 3


def test_template_example_package_downloads(seeded, editor):
    res = editor.get(f"{IMPORTS}/templates/learning-path-example.md")
    assert res.status_code == 200 and b"tpa.learning-path/1" in res.data
