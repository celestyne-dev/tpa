"""Publishing Studio: digital product imports (tpa.product/1)."""

from __future__ import annotations

import io
import pathlib
import zipfile

import pytest
import yaml
from sqlalchemy import func, select

from app.extensions import db
from app.models import (
    Entitlement,
    MediaAsset,
    Product,
    ProductFile,
    ProductFileVersion,
    ProductPrice,
    PublishJob,
)

from .conftest import csrf


def _template(api) -> bytes:
    res = api.get("/api/v1/admin/imports/templates/product-package.zip")
    assert res.status_code == 200
    return res.get_data()


def _rezip(data: bytes, change=None, extra=None, drop=()) -> bytes:
    """Rewrite the template ZIP: edit product.yaml with ``change``, add/drop files."""
    source = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            name = info.filename.split("/", 1)[1]
            if name in drop:
                continue
            content = source.read(info)
            if name == "product.yaml" and change:
                doc = yaml.safe_load(content)
                change(doc)
                content = yaml.safe_dump(doc, sort_keys=False).encode()
            target.writestr(info.filename, content)
        for name, content in (extra or {}).items():
            target.writestr(f"product-package/{name}", content)
    return out.getvalue()


def _preview(api, data, filename="product.zip"):
    return api.c.post(
        "/api/v1/admin/imports/preview",
        data={"kind": "product", "file": (io.BytesIO(data), filename)},
        headers=csrf(api.c),
        content_type="multipart/form-data",
    )


def _commit(api, job_id, **body):
    return api.post(f"/api/v1/admin/imports/{job_id}/commit", json=body)


def _count(app, model, *where):
    with app.app_context():
        return db.session.scalar(select(func.count()).select_from(model).where(*where))


def _private_files(app):
    root = pathlib.Path(app.config["PRODUCT_FILES_ROOT"])
    return [p for p in root.rglob("*") if p.is_file()] if root.exists() else []


@pytest.fixture()
def manager(app, as_role):
    return as_role("product_manager")


def test_product_package_imports_a_private_draft(app, manager):
    res = _preview(manager, _template(manager))
    assert res.status_code == 201, res.get_json()
    job = res.get_json()["data"]
    item = job["preview"]["items"][0]
    assert item["errors"] == [], item["errors"]
    assert item["summary"]["files"][0]["name"] == "confidence-workbook.pdf"
    assert item["summary"]["sales_status"] == "coming_soon"
    assert _count(app, Product) == 0 and _private_files(app) == []

    res = _commit(manager, job["id"])
    assert res.status_code == 200, res.get_json()
    records = res.get_json()["data"]["records"]
    assert [r["type"] for r in records] == ["media", "media", "product"]
    with app.app_context():
        product = db.session.get(Product, records[-1]["id"])
        assert product.status == "draft" and product.sales_status == "coming_soon"
        assert product.published_at is None and product.published_snapshot is None
        assert product.edition == "2027 Edition" and product.product_type == "workbook"
        assert product.benefits == ["30 guided prompts", "Weekly confidence check-ins"]
        assert product.cover_media_id == records[0]["id"]
        assert product.gallery == [records[1]["id"]]
        assert [f.title for f in product.files] == ["Workbook (PDF, A4)"]
        version = db.session.scalar(select(ProductFileVersion))
        assert version.file_format == "pdf"
        assert product.prices == []  # no prices unless the package states them
        assert db.session.scalar(select(func.count()).select_from(Entitlement)) == 0
        assert db.session.scalar(select(func.count()).select_from(PublishJob)) == 0
        key = version.storage_key
        from app.models import ProductSample

        sample = db.session.scalar(select(ProductSample))
        assert sample.title == "First pages (free sample)" and sample.product_id == product.id
        sample_key = sample.storage_key
    assert item["summary"]["samples"][0]["name"] == "first-pages.pdf"
    # The protected file is in private product storage, never in public media; the free
    # sample is stored apart under samples/.
    files = _private_files(app)
    assert sorted(p.name for p in files) == sorted(
        [pathlib.Path(key).name, pathlib.Path(sample_key).name]
    )
    assert sample_key.startswith("samples/") and not key.startswith("samples/")
    public = pathlib.Path(app.config["MEDIA_ROOT"]) / "public"
    assert not any(p.suffix == ".pdf" for p in public.rglob("*"))


def test_explicit_draft_prices_are_added_for_price_managers(app, manager):
    data = _rezip(
        _template(manager),
        lambda d: d.update(
            prices=[{"currency": "USD", "amount": "12.00"}, {"currency": "KES", "amount": 1500}]
        ),
    )
    job = _preview(manager, data).get_json()["data"]
    item = job["preview"]["items"][0]
    assert item["errors"] == [], item["errors"]
    assert item["summary"]["prices"] == [
        {"currency": "USD", "amount_minor": 1200},
        {"currency": "KES", "amount_minor": 150000},
    ]
    assert _commit(manager, job["id"]).status_code == 200
    with app.app_context():
        product = db.session.scalar(select(Product))
        assert sorted((p.currency, p.amount_minor) for p in product.prices) == [
            ("KES", 150000),
            ("USD", 1200),
        ]
        assert product.status == "draft" and product.sales_status == "coming_soon"


@pytest.mark.parametrize(
    "change, extra, message",
    [
        (lambda d: d.update(product_type="bundle"), None, "product_type must be one of"),
        (lambda d: d.update(product_type="membership"), None, "product_type must be one of"),
        (lambda d: d.pop("title"), None, "title is required"),
        (
            lambda d: d.update(files=[{"file": "files/tool.exe", "title": "Tool"}]),
            {"files/tool.exe": b"MZ\x90\x00" + b"\x00" * 200},
            "Executable files are not accepted",
        ),
        (
            lambda d: d.update(files=[{"file": "files/fake.pdf", "title": "Fake"}]),
            {"files/fake.pdf": b"not really a pdf at all"},
            "fake.pdf",
        ),
        (
            lambda d: d["files"][0].update(protected=False),
            None,
            "always protected",
        ),
        (lambda d: d.update(files=[{"file": "../secret.pdf"}]), None, "outside the package"),
        (lambda d: d.update(cover_image={"file": "media/missing.jpg"}), None, "not an image"),
        (
            lambda d: d.update(prices=[{"currency": "XYZ", "amount": 1}]),
            None,
            "unsupported currency",
        ),
        (lambda d: d.update(prices=[{"currency": "USD", "amount": "12.345"}]), None, "valid USD"),
        (
            lambda d: (d.pop("description_file"), d.update(description="<b>bold</b>")),
            None,
            "raw HTML is not allowed",
        ),
    ],
)
def test_invalid_products_are_reported_and_nothing_is_created(app, manager, change, extra, message):
    job = _preview(manager, _rezip(_template(manager), change, extra)).get_json()["data"]
    errors = " ".join(job["preview"]["items"][0]["errors"])
    assert message in errors, errors
    assert _commit(manager, job["id"]).status_code == 400
    assert _count(app, Product) == 0 and _private_files(app) == []


def test_usd_first_price_shorthand(app, manager):
    """``price: "19.99"`` without a currency is in the primary currency (USD); a KES amount
    must say so. Nothing is converted."""
    data = _rezip(_template(manager), lambda d: d.update(price="19.99", edition="2027 Edition"))
    item = _preview(manager, data).get_json()["data"]["preview"]["items"][0]
    assert item["errors"] == [], item["errors"]
    assert item["summary"]["prices"] == [{"currency": "USD", "amount_minor": 1999}]
    data = _rezip(_template(manager), lambda d: d.update(price="2500", currency="KES"))
    item = _preview(manager, data).get_json()["data"]["preview"]["items"][0]
    assert item["summary"]["prices"] == [{"currency": "KES", "amount_minor": 250000}]


def test_status_and_sales_fields_are_ignored(app, manager):
    data = _rezip(
        _template(manager), lambda d: d.update(status="published", sales_status="on_sale")
    )
    job = _preview(manager, data).get_json()["data"]
    warnings = " ".join(job["preview"]["items"][0]["warnings"])
    assert "status was ignored" in warnings and "sales_status was ignored" in warnings
    assert _commit(manager, job["id"]).status_code == 200
    with app.app_context():
        product = db.session.scalar(select(Product))
        assert product.status == "draft" and product.sales_status == "coming_soon"


def test_failure_after_storing_files_removes_them_and_the_product(app, manager, monkeypatch):
    from app.services.commerce import product_admin

    def broken(product, data, actor):
        raise RuntimeError("price service down")

    monkeypatch.setattr(product_admin, "set_price", broken)
    data = _rezip(_template(manager), lambda d: d.update(prices=[{"currency": "USD", "amount": 5}]))
    media_before = _count(app, MediaAsset)
    job = _preview(manager, data).get_json()["data"]
    assert _commit(manager, job["id"]).status_code == 500
    assert _count(app, Product) == 0 and _count(app, ProductFile) == 0
    assert _count(app, ProductPrice) == 0 and _count(app, MediaAsset) == media_before
    assert _private_files(app) == []


def test_undo_removes_the_draft_product_its_private_files_and_images(app, manager):
    media_before = _count(app, MediaAsset)
    job = _preview(manager, _template(manager)).get_json()["data"]
    assert _commit(manager, job["id"]).status_code == 200
    assert len(_private_files(app)) == 2  # the paid file and the free sample
    res = manager.post(f"/api/v1/admin/imports/{job['id']}/undo")
    assert res.status_code == 200, res.get_json()
    assert _count(app, Product) == 0 and _count(app, ProductFileVersion) == 0
    assert _count(app, MediaAsset) == media_before
    assert _private_files(app) == []


def test_undo_is_refused_after_the_product_is_edited(app, manager):
    job = _preview(manager, _template(manager)).get_json()["data"]
    product_id = _commit(manager, job["id"]).get_json()["data"]["records"][-1]["id"]
    with app.app_context():
        product = db.session.get(Product, product_id)
        product.lock_version += 1
        db.session.commit()
    assert manager.post(f"/api/v1/admin/imports/{job['id']}/undo").status_code == 409
    assert _count(app, Product) == 1


def test_slug_conflicts_and_permissions(app, manager, as_role):
    assert (
        _commit(manager, _preview(manager, _template(manager)).get_json()["data"]["id"]).status_code
        == 200
    )
    job = _preview(manager, _template(manager)).get_json()["data"]
    assert any("already used by another product" in e for e in job["preview"]["items"][0]["errors"])
    editor = as_role("editor")
    assert _preview(editor, _template(manager)).status_code == 403


def test_single_yaml_product_without_files(app, manager):
    text = yaml.safe_dump(
        {
            "schema": "tpa.product/1",
            "product_type": "ebook",
            "slug": "plain-ebook",
            "title": "Plain ebook",
            "edition": "2027 Edition",
        }
    )
    res = manager.post(
        "/api/v1/admin/imports/preview",
        json={"kind": "product", "text": text, "filename": "product.yaml"},
    )
    job = res.get_json()["data"]
    assert job["preview"]["items"][0]["errors"] == []
    assert _commit(manager, job["id"]).status_code == 200
    with app.app_context():
        assert db.session.scalar(select(Product.title)) == "Plain ebook"


def test_a_paid_file_cannot_also_be_a_sample_and_undo_removes_samples(app, manager):
    bad = _rezip(
        _template(manager),
        lambda d: d.update(samples=[{"file": "files/confidence-workbook.pdf"}]),
    )
    item = _preview(manager, bad).get_json()["data"]["preview"]["items"][0]
    assert any("paid file cannot also be a public sample" in e for e in item["errors"])

    job = _preview(manager, _template(manager)).get_json()["data"]
    assert _commit(manager, job["id"]).status_code == 200
    from app.models import ProductSample

    assert _count(app, ProductSample) == 1
    res = manager.post(f"/api/v1/admin/imports/{job['id']}/undo", json={})
    assert res.status_code == 200, res.get_json()
    assert _count(app, ProductSample) == 0 and _count(app, Product) == 0
    assert _private_files(app) == []
