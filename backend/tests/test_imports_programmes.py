"""Publishing Studio: complete learning programme imports (tpa.programme/1)."""

from __future__ import annotations

import io
import secrets

import pytest
import yaml
from sqlalchemy import func, select

from app.extensions import db
from app.models import (
    Assessment,
    AssessmentQuestion,
    Course,
    CourseCertificate,
    CourseEnrollment,
    CourseLesson,
    CourseModule,
    Entitlement,
    MediaAsset,
    Product,
    PublishJob,
)

from .conftest import csrf, make_zip

TEMPLATES = "app/data/import_templates"


def _template_yaml():
    with open(f"{TEMPLATES}/programme-example.yaml", encoding="utf-8") as handle:
        return handle.read()


def _preview(api, text=None, *, data=None, filename="programme.yaml"):
    if data is not None:
        return api.c.post(
            "/api/v1/admin/imports/preview",
            data={"kind": "programme", "file": (io.BytesIO(data), filename)},
            headers=csrf(api.c),
            content_type="multipart/form-data",
        )
    return api.post(
        "/api/v1/admin/imports/preview",
        json={"kind": "programme", "text": text, "filename": filename},
    )


def _commit(api, job_id, **body):
    return api.post(f"/api/v1/admin/imports/{job_id}/commit", json=body)


def _count(app, model, *where):
    with app.app_context():
        return db.session.scalar(select(func.count()).select_from(model).where(*where))


def _mutate(text, change):
    doc = yaml.safe_load(text)
    change(doc)
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)


@pytest.fixture()
def editor(app, as_role):
    return as_role("editor")


def test_single_file_programme_imports_as_a_draft_hierarchy(app, editor):
    res = _preview(editor, _template_yaml())
    assert res.status_code == 201, res.get_json()
    job = res.get_json()["data"]
    item = job["preview"]["items"][0]
    assert item["errors"] == [], item["errors"]
    assert item["summary"]["format"] == "challenge"
    assert item["summary"]["lesson_count"] == 3
    assert [a["questions"] for a in item["summary"]["assessments"]] == [2, 2]
    assert _count(app, Course) == 0  # the dry run kept nothing

    res = _commit(editor, job["id"])
    assert res.status_code == 200, res.get_json()
    with app.app_context():
        course = db.session.scalar(select(Course).where(Course.slug == "example-7-day-calm-reset"))
        assert course.status == "draft" and course.published_at is None
        assert course.format == "challenge" and course.level == "beginner"
        assert course.outcomes[-1] == "Self-regulation"  # skills join the outcomes
        modules = course.modules
        assert [m.title for m in modules] == ["Days 1-3: Notice", "Days 4-7: Practise"]
        lessons = [lesson for m in modules for lesson in m.lessons]
        assert [lesson.status for lesson in lessons] == ["draft"] * 3
        first = lessons[0]
        types = [b["type"] for b in first.body]
        assert types[:2] == ["paragraph", "heading"]
        assert "key_points" in types and "exercise" in types
        assert types[-1] == "exercise"  # reflection question appended
        quiz = db.session.scalar(select(Assessment).where(Assessment.title == "Check-in quiz"))
        assert quiz.lesson_id == lessons[-1].id and quiz.status == "draft"
        questions = sorted(quiz.questions, key=lambda q: q.position)
        assert questions[0].correct == ["c"] and questions[1].correct == ["true"]
        assert db.session.scalar(select(func.count()).select_from(CourseEnrollment)) == 0
        assert db.session.scalar(select(func.count()).select_from(CourseCertificate)) == 0
        assert db.session.scalar(select(func.count()).select_from(Entitlement)) == 0
        assert db.session.scalar(select(func.count()).select_from(PublishJob)) == 0


def test_zip_programme_with_folders_images_and_undo(app, editor):
    zipped = editor.get("/api/v1/admin/imports/templates/programme-package.zip")
    assert zipped.status_code == 200
    media_before = _count(app, MediaAsset)
    job = _preview(editor, data=zipped.get_data(), filename="programme.zip").get_json()["data"]
    item = job["preview"]["items"][0]
    assert item["errors"] == [], item["errors"]
    res = _commit(editor, job["id"])
    assert res.status_code == 200, res.get_json()
    records = res.get_json()["data"]["records"]
    assert [r["type"] for r in records] == ["media", "course"]
    with app.app_context():
        course = db.session.get(Course, records[1]["id"])
        assert course.format == "masterclass"
        assert course.cover_media_id == records[0]["id"]
        lesson = db.session.scalar(
            select(CourseLesson).where(CourseLesson.slug == "notice-the-critic")
        )
        image = next(b for b in lesson.body if b["type"] == "image")
        assert image["media_id"] == records[0]["id"]
        final = db.session.scalar(
            select(Assessment).where(Assessment.title == "Where is your confidence now?")
        )
        three = db.session.scalar(
            select(CourseLesson).where(CourseLesson.slug == "the-ten-minute-prep")
        )
        assert final.lesson_id == three.id
    assert _count(app, MediaAsset) == media_before + 1

    res = editor.post(f"/api/v1/admin/imports/{job['id']}/undo")
    assert res.status_code == 200, res.get_json()
    assert _count(app, Course) == 0
    assert _count(app, CourseModule) == 0 and _count(app, CourseLesson) == 0
    assert _count(app, AssessmentQuestion) == 0
    assert _count(app, MediaAsset) == media_before


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda d: d.pop("title"), "title is required"),
        (lambda d: d.update(format="learning_path"), "Learning paths"),
        (lambda d: d.update(format="webinar"), "format must be one of"),
        (lambda d: d.update(modules=[]), "at least one module"),
        (lambda d: d["modules"][0].pop("title"), "Module 1: title is required"),
        (
            lambda d: d["modules"][0]["lessons"][0].update(content="<script>x</script>"),
            "raw HTML is not allowed",
        ),
        (
            lambda d: d["modules"][0]["lessons"][0].update(content="::: cta\ntitle: x\n:::"),
            "block 1: Unknown block type",
        ),
        (
            lambda d: d["modules"][1]["assessments"][0]["questions"][0].update(correct="Nope"),
            "is not an option",
        ),
        (lambda d: d.update(access={"type": "premium"}), "need access.product"),
        (lambda d: d.update(level="expert"), "level"),
        (lambda d: d.update(schema="tpa.course/9"), "schema must be"),
    ],
)
def test_invalid_programmes_are_reported_and_nothing_is_created(app, editor, change, message):
    job = _preview(editor, _mutate(_template_yaml(), change)).get_json()["data"]
    errors = " ".join(job["preview"]["items"][0]["errors"])
    assert message in errors, errors
    assert _commit(editor, job["id"]).status_code == 400
    assert _count(app, Course) == 0 and _count(app, CourseLesson) == 0


def test_invalid_yaml_and_missing_programme_file(app, editor):
    job = _preview(editor, "title: [oops").get_json()["data"]
    assert "not valid YAML" in " ".join(job["preview"]["items"][0]["errors"])
    job = _preview(editor, data=make_zip({"readme.md": "x"}), filename="p.zip").get_json()["data"]
    assert "programme.yaml" in " ".join(job["preview"]["items"][0]["errors"])


def test_premium_programme_links_an_existing_product_without_granting_access(app, editor):
    with app.app_context():
        db.session.add(
            Product(
                public_id=secrets.token_hex(8),
                slug="calm-workbook",
                product_type="course",
                title="Calm Workbook",
                status="draft",
                pricing_model="paid",
            )
        )
        db.session.commit()
    text = _mutate(
        _template_yaml(), lambda d: d.update(access={"type": "premium", "product": "calm-workbook"})
    )
    job = _preview(editor, text).get_json()["data"]
    assert job["preview"]["items"][0]["errors"] == []
    assert _commit(editor, job["id"]).status_code == 200
    with app.app_context():
        course = db.session.scalar(select(Course))
        assert course.access_type == "premium" and course.product.slug == "calm-workbook"
        assert db.session.scalar(select(func.count()).select_from(Entitlement)) == 0


def test_course_slug_conflict_and_override(app, editor):
    assert (
        _commit(editor, _preview(editor, _template_yaml()).get_json()["data"]["id"]).status_code
        == 200
    )
    job = _preview(editor, _template_yaml()).get_json()["data"]
    assert any("already used by another course" in e for e in job["preview"]["items"][0]["errors"])
    res = _commit(
        editor, job["id"], items=[{"index": 0, "slug": "calm-reset-2"}], allow_duplicate=True
    )
    assert res.status_code == 200, res.get_json()
    assert _count(app, Course) == 2


def test_failure_during_commit_rolls_back_the_whole_programme(app, editor, monkeypatch):
    from app.services.courses import assessments

    original = assessments.save_question
    seen = []

    def flaky(assessment, data, actor, question=None):
        seen.append(1)
        if len(seen) == 7:  # dry run used 4 calls; fail on the 3rd real one
            raise RuntimeError("disk full")
        return original(assessment, data, actor, question)

    monkeypatch.setattr(assessments, "save_question", flaky)
    job = _preview(editor, _template_yaml()).get_json()["data"]
    assert job["preview"]["items"][0]["errors"] == []
    assert _commit(editor, job["id"]).status_code == 500
    assert _count(app, Course) == 0 and _count(app, CourseModule) == 0
    assert _count(app, CourseLesson) == 0 and _count(app, Assessment) == 0


def test_undo_is_refused_after_a_lesson_is_edited(app, editor):
    job = _preview(editor, _template_yaml()).get_json()["data"]
    data = _commit(editor, job["id"]).get_json()["data"]
    course_id = data["records"][0]["id"]
    with app.app_context():
        lesson = db.session.scalar(select(CourseLesson).order_by(CourseLesson.id))
        lesson.lock_version += 1
        db.session.commit()
    res = editor.post(f"/api/v1/admin/imports/{job['id']}/undo")
    assert res.status_code == 409
    assert _count(app, Course, Course.id == course_id) == 1


def test_programme_imports_need_course_permissions(app, as_role):
    moderator = as_role("moderator")
    assert _preview(moderator, _template_yaml()).status_code == 403


def test_existing_courses_are_never_changed(app, editor):
    assert (
        _commit(editor, _preview(editor, _template_yaml()).get_json()["data"]["id"]).status_code
        == 200
    )
    with app.app_context():
        before = [(c.id, c.title, c.lock_version) for c in db.session.scalars(select(Course))]
    other = _mutate(_template_yaml(), lambda d: d.update(slug="a-different-one", title="Different"))
    assert _commit(editor, _preview(editor, other).get_json()["data"]["id"]).status_code == 200
    with app.app_context():
        after = {c.id: (c.id, c.title, c.lock_version) for c in db.session.scalars(select(Course))}
    for row in before:
        assert after[row[0]] == row
