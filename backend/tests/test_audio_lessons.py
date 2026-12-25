"""Audio lessons: MP3/M4A course files, the lesson audio block and secure playback."""

from __future__ import annotations

import pytest

from app.commerce.files import FileRejected, validate_file
from app.extensions import db

from .test_commerce_catalogue import PRODUCTS, _create, _upload
from .test_courses_admin import COURSES, add_lesson, add_module, create_course, lesson_body
from .test_courses_learning import LEARN, _pay, _verified

# A minimal MPEG-1 Layer III frame header (+ padding) and an ID3-tagged variant.
MP3 = b"\xff\xfb\x90\x64" + b"\x00" * 1200
ID3_MP3 = b"ID3\x04\x00\x00\x00\x00\x00\x0a" + b"\x00" * 10 + MP3
M4A = b"\x00\x00\x00\x18ftypM4A \x00\x00\x02\x00isomM4A " + b"\x00\x00\x00\x08moov" + b"\x00" * 64


@pytest.mark.parametrize(
    ("data", "name", "kind"),
    [(MP3, "a.mp3", "mp3"), (ID3_MP3, "b.mp3", "mp3"), (M4A, "c.m4a", "m4a")],
)
def test_audio_files_are_recognised(tmp_path, data, name, kind):
    path = tmp_path / name
    path.write_bytes(data)
    assert validate_file(path, name, {}).format.key == kind


def test_disguised_or_damaged_audio_is_refused(tmp_path):
    path = tmp_path / "x.mp3"
    path.write_bytes(b"MZ\x90\x00" + b"\x00" * 100)
    with pytest.raises(FileRejected):
        validate_file(path, "x.mp3", {})
    path.write_bytes(b"ID3\x04\x00\x00\x00\x00\x00\x7f" + b"\x00" * 30)  # tag, no audio
    with pytest.raises(FileRejected):
        validate_file(path, "x.mp3", {})
    path.write_bytes(MP3)
    with pytest.raises(FileRejected):
        validate_file(path, "x.m4a", {})  # content and name disagree


@pytest.fixture()
def audio_course(seeded, as_role, paystack):
    admin = as_role("super_admin", email="owner@example.org")
    product = _create(admin, "Calm Audio Course", product_type="course", short_description="Audio.")
    assert _upload(admin, product["id"], name="guide.pdf", title="Guide").status_code == 201
    res = _upload(admin, product["id"], data=MP3, name="breathing.mp3", title="Breathing")
    assert res.status_code == 201, res.get_json()
    assert (
        admin.post(
            f"{PRODUCTS}/{product['id']}/prices", {"currency": "USD", "amount_minor": 1900}
        ).status_code
        == 201
    )
    files = admin.get(f"{PRODUCTS}/{product['id']}").get_json()["data"]["files"]
    ids = {f["title"]: f.get("public_id", f["id"]) for f in files}
    course = create_course(
        admin, "Calm Audio Course", access_type="premium", product_id=product["id"]
    )
    module = add_module(admin, course["id"])
    # An audio block must point at an audio file.
    bad = admin.post(
        f"{COURSES}/{course['id']}/modules/{module['id']}/lessons",
        {
            "title": "Wrong file",
            "body": lesson_body(blocks=[{"type": "audio", "file_id": ids["Guide"]}]),
        },
    )
    assert bad.status_code == 400
    lesson = add_lesson(
        admin,
        course["id"],
        module["id"],
        "Breathe",
        body=lesson_body(
            blocks=[
                {
                    "type": "audio",
                    "file_id": ids["Breathing"],
                    "title": "Guided breathing",
                    "transcript": "Breathe in slowly.",
                }
            ]
        ),
    )
    assert admin.post(f"{COURSES}/{course['id']}/publish", {}).status_code == 200
    assert (
        admin.patch(f"{PRODUCTS}/{product['id']}", {"sales_status": "on_sale"}).status_code == 200
    )
    assert admin.post(f"{PRODUCTS}/{product['id']}/publish").status_code == 200
    from .conftest import enable_test_checkout

    enable_test_checkout(seeded)
    with seeded.app_context():
        from app.models import Product

        public_id = db.session.get(Product, product["id"]).public_id
    return {"public_id": public_id, "lesson": lesson, "paystack": paystack, "course": course}


def test_audio_plays_only_for_entitled_learners(seeded, audio_course, client):
    url = f"{LEARN}/calm-audio-course/lessons/{audio_course['lesson']['slug']}"
    preview = client.get("/api/v1/courses/calm-audio-course").get_json()["data"]
    assert "Breathe in slowly" not in str(preview)
    shopper = _verified(seeded)
    assert shopper.get(url).status_code in (403, 409)
    _pay(client, audio_course, shopper)
    body = shopper.get(url).get_json()["data"]["lesson"]["body"]
    audio = next(b for b in body if b["type"] == "audio")
    assert audio["transcript"] == "Breathe in slowly."
    assert audio["file"]["mime_type"] == "audio/mpeg" and audio["file"]["format"] == "MP3"
    auth = shopper.post(
        f"/api/v1/account/library/{audio['file']['entitlement_id']}/downloads",
        {"version_id": audio["file"]["version_id"]},
    )
    assert auth.status_code == 200
    served = shopper.get(auth.get_json()["data"]["url"])
    assert served.status_code == 200 and served.mimetype == "audio/mpeg"
    assert served.headers["Cache-Control"] == "private, no-store"
    assert client.get(auth.get_json()["data"]["url"]).status_code in (401, 403, 404)
