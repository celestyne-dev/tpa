"""Public product samples: separate from paid files, entitlements and downloads."""

from __future__ import annotations

from sqlalchemy import select

from app.extensions import db
from app.models import AuditLog, Entitlement, ProductFile, ProductSample

from .conftest import minimal_pdf
from .test_audio_lessons import MP3
from .test_commerce_catalogue import PRODUCTS, _create, _sellable


def _sample(api, product_id, data=None, name="excerpt.pdf", **form):
    return api.upload(
        f"{PRODUCTS}/{product_id}/samples", minimal_pdf() if data is None else data, name, **form
    )


def test_samples_are_public_only_while_published_and_never_paid_files(seeded, as_role, client):
    admin = as_role("super_admin", email="owner@example.org")
    product = _sellable(admin)
    res = _sample(admin, product["id"], title="First chapter")
    assert res.status_code == 201, res.get_json()
    assert _sample(admin, product["id"], data=MP3, name="clip.mp3").status_code == 201
    with seeded.app_context():
        assert db.session.scalar(select(db.func.count()).select_from(ProductFile)) == 1
        assert db.session.scalar(select(db.func.count()).select_from(Entitlement)) == 0
        assert db.session.scalar(select(AuditLog).where(AuditLog.action == "product_sample.added"))
        paid = db.session.scalar(select(ProductFile))
        paid_id = paid.public_id
    detail = client.get(f"/api/v1/shop/products/{product['slug']}").get_json()["data"]
    assert [s["title"] for s in detail["samples"]] == ["First chapter", "clip"]
    url = detail["samples"][0]["url"]
    got = client.get(url)
    assert got.status_code == 200 and got.mimetype == "application/pdf"
    assert got.data.startswith(b"%PDF-")
    assert "attachment" in got.headers["Content-Disposition"]
    audio = client.get(detail["samples"][1]["url"])
    assert audio.status_code == 200 and audio.mimetype == "audio/mpeg"
    # The sample address never reaches a paid file.
    assert (
        client.get(f"/api/v1/shop/products/{product['slug']}/samples/{paid_id}").status_code == 404
    )
    # Unpublished products' samples are not served.
    with seeded.app_context():
        from app.models import Product

        db.session.get(Product, product["id"]).status = "draft"
        db.session.commit()
    assert client.get(url).status_code == 404


def test_sample_validation_limits_and_permissions(seeded, as_role):
    admin = as_role("super_admin", email="owner@example.org")
    product = _create(admin, "Sampled Workbook", short_description="A workbook.")
    assert (
        _sample(admin, product["id"], data=b"PK\x03\x04" + b"\x00" * 60, name="x.zip").status_code
        == 400
    )
    assert _sample(admin, product["id"], data=b"MZ" + b"\x00" * 60, name="x.pdf").status_code == 400
    for _ in range(3):
        assert _sample(admin, product["id"]).status_code == 201
    assert _sample(admin, product["id"]).status_code == 400  # at most three
    samples = admin.get(f"{PRODUCTS}/{product['id']}/samples").get_json()["data"]
    viewer = as_role("analyst")
    assert (
        viewer.delete(f"{PRODUCTS}/{product['id']}/samples/{samples[0]['id']}").status_code == 403
    )
    assert admin.delete(f"{PRODUCTS}/{product['id']}/samples/{samples[0]['id']}").status_code == 200
    with seeded.app_context():
        assert db.session.scalar(select(db.func.count()).select_from(ProductSample)) == 2
