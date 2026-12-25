"""Publishing Studio exports: programme and product packages, quote CSV — round trips."""

from __future__ import annotations

import io
import zipfile

import yaml
from sqlalchemy import select

from app.extensions import db
from app.models import Article, Assessment, Course, Product, ProductFileVersion

from .conftest import csrf


def _preview_file(api, kind, data, filename):
    return api.c.post(
        "/api/v1/admin/imports/preview",
        data={"kind": kind, "file": (io.BytesIO(data), filename)},
        headers=csrf(api.c),
        content_type="multipart/form-data",
    )


def _import(api, kind, data, filename):
    job = _preview_file(api, kind, data, filename).get_json()["data"]
    assert all(not i["errors"] for i in job["preview"]["items"]), job["preview"]["items"]
    res = api.post(f"/api/v1/admin/imports/{job['id']}/commit", json={"allow_duplicate": True})
    assert res.status_code == 200, res.get_json()
    return res.get_json()["data"]["records"]


def _rewrite(zip_bytes, entry, change):
    source = zipfile.ZipFile(io.BytesIO(zip_bytes))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            content = source.read(info)
            if info.filename.endswith("/" + entry):
                doc = yaml.safe_load(content)
                change(doc)
                content = yaml.safe_dump(doc, sort_keys=False).encode()
            target.writestr(info.filename, content)
    return out.getvalue()


def _block(block):
    """A lesson block without server-generated ids (uids, checklist item ids)."""
    out = {k: v for k, v in block.items() if k != "uid"}
    if out.get("type") == "checklist":
        out["items"] = [i["text"] if isinstance(i, dict) else i for i in out["items"]]
    return out


def _course_shape(course):
    modules = []
    for m in sorted(course.modules, key=lambda m: m.position):
        lessons = [
            (
                lesson.slug,
                lesson.title,
                [_block(b) for b in lesson.body],
            )
            for lesson in sorted(m.lessons, key=lambda x: x.position)
        ]
        modules.append((m.title, m.description, lessons))
    assessments = []
    for a in db.session.scalars(
        select(Assessment).where(Assessment.course_id == course.id).order_by(Assessment.position)
    ):
        assessments.append(
            (
                a.title,
                a.kind,
                a.passing_score,
                [
                    (q.kind, q.prompt, [o["text"] for o in q.options], q.correct)
                    for q in a.questions
                ],
            )
        )
    return (
        course.format,
        course.level,
        course.outcomes,
        course.cover_media_id,
        modules,
        assessments,
    )


def test_programme_export_reimports_to_the_same_structure(app, as_role):
    editor = as_role("editor")
    package = editor.get("/api/v1/admin/imports/templates/programme-package.zip").get_data()
    course_id = [
        r for r in _import(editor, "programme", package, "p.zip") if r["type"] == "course"
    ][0]["id"]
    res = editor.get(f"/api/v1/admin/courses/{course_id}/export")
    assert res.status_code == 200 and res.mimetype == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(res.get_data())).namelist()
    assert any(n.endswith("programme.yaml") for n in names)
    assert any("/media/" in n for n in names)  # the cover and lesson image travel with it
    assert not any("enrol" in n or "learner" in n for n in names)
    again = _rewrite(
        res.get_data(), "programme.yaml", lambda d: d.update(slug="round-trip-masterclass")
    )
    new_id = [r for r in _import(editor, "programme", again, "p.zip") if r["type"] == "course"][0][
        "id"
    ]
    with app.app_context():
        first, second = db.session.get(Course, course_id), db.session.get(Course, new_id)
        assert second.slug == "round-trip-masterclass" and second.status == "draft"
        assert _course_shape(first) == _course_shape(second)


def test_product_export_reimports_with_its_private_file(app, as_role):
    manager = as_role("product_manager")
    package = manager.get("/api/v1/admin/imports/templates/product-package.zip").get_data()
    product_id = _import(manager, "product", package, "p.zip")[-1]["id"]
    res = manager.get(f"/api/v1/admin/products/{product_id}/export")
    assert res.status_code == 200
    archive = zipfile.ZipFile(io.BytesIO(res.get_data()))
    product_yaml = next(n for n in archive.namelist() if n.endswith("product.yaml"))
    doc = yaml.safe_load(archive.read(product_yaml))
    assert (
        "prices" not in doc
        and "Prices, orders and customer access are not exported." in doc["notes"]
    )
    assert any(n.endswith(".pdf") for n in archive.namelist())
    again = _rewrite(res.get_data(), "product.yaml", lambda d: d.update(slug="round-trip-workbook"))
    new_id = _import(manager, "product", again, "p.zip")[-1]["id"]
    with app.app_context():
        a, b = db.session.get(Product, product_id), db.session.get(Product, new_id)
        for field in (
            "title",
            "edition",
            "benefits",
            "included",
            "faq",
            "audience",
            "cover_media_id",
            "gallery",
            "description",
        ):
            assert getattr(a, field) == getattr(b, field), field
        shas = [
            db.session.scalar(
                select(ProductFileVersion.sha256).where(ProductFileVersion.file_id == p.files[0].id)
            )
            for p in (a, b)
        ]
        assert shas[0] == shas[1]
        assert b.status == "draft" and b.prices == []


def test_quote_collection_csv_export_reimports(app, as_role):
    editor = as_role("editor")
    csv_bytes = editor.get("/api/v1/admin/imports/templates/quotes-example.csv").get_data()
    article_id = _import(editor, "quotes", csv_bytes, "q.csv")[0]["id"]
    res = editor.get(f"/api/v1/admin/articles/{article_id}/export?format=csv")
    assert res.status_code == 200 and res.mimetype == "text/csv"
    again = res.get_data().replace(b"example-quotes-for-courage", b"courage-again")
    new_id = _import(editor, "quotes", again, "q.csv")[0]["id"]
    with app.app_context():
        a, b = db.session.get(Article, article_id), db.session.get(Article, new_id)
        assert a.body == b.body


def test_exports_need_edit_permissions(app, as_role):
    viewer = as_role("analyst")
    assert viewer.get("/api/v1/admin/courses/1/export").status_code == 403
    assert viewer.get("/api/v1/admin/products/1/export").status_code == 403
