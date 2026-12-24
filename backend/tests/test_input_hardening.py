"""Phase 0.1: linear-time parsing of Range headers and plain-text HTML checks.

The former regular expressions backtracked quadratically on crafted input (CodeQL
py/polynomial-redos). These tests pin the accepted formats so behaviour is unchanged, and
check malformed, oversized and hostile inputs are handled quickly."""

from __future__ import annotations

import time

import pytest

from app.services.commerce.downloads import _is_continuation, _range_start
from app.utils.validation import plain_text_problem

from .test_commerce_checkout import shop  # noqa: F401
from .test_download_delivery import _bought, _count, _link

FAST = 0.5  # seconds; the old patterns took far longer on the hostile inputs below


def _timed(fn, *args):
    started = time.perf_counter()
    result = fn(*args)
    elapsed = time.perf_counter() - started
    assert elapsed < FAST, f"{fn.__name__} took {elapsed:.2f}s"
    return result


# ---- Range header ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "header, start",
    [
        ("bytes=0-", "0"),
        ("bytes=0-1023", "0"),
        ("bytes=1024-", "1024"),
        ("bytes=-500", ""),
        ("bytes=0-1,5-9", "0"),
        (" bytes = 0 - 9", "0"),
        ("bytes=\t10\t-", "10"),
        ("bytes=00-", "00"),
    ],
)
def test_valid_range_headers_keep_their_meaning(header, start):
    assert _range_start(header) == start


@pytest.mark.parametrize(
    "header",
    [
        "bytes",
        "bytes=",
        "bytes=5",
        "bytes=abc-",
        "bytes=1 2-",
        "bytes=0 , 1-",
        "BYTES=0-",  # the unit was always case-sensitive
        "items=0-1",
        "=0-",
        "bytes:0-",
    ],
)
def test_malformed_range_headers_are_continuations(header):
    assert _range_start(header) is None
    assert _is_continuation(header) is True


def test_missing_range_header_starts_a_download():
    assert _is_continuation(None) is False
    assert _is_continuation("") is False


@pytest.mark.parametrize(
    "header",
    [
        "bytes=" + " " * 100_000 + "x",
        "bytes=" + " " * 100_000 + "0-",
        " " * 100_000 + "bytes=0-",
        "bytes=" + "9" * 100_000,
        "bytes=" + "0-," * 50_000,
        "\x00" * 10_000,
    ],
)
def test_hostile_range_headers_are_fast_and_treated_as_continuations(header):
    assert _timed(_is_continuation, header) is True


def test_download_with_a_hostile_range_header_is_capped_not_slow(shop, client):  # noqa: F811
    shopper, item, version = _bought(shop, client)
    url = _link(shopper, item, version)
    started = time.perf_counter()
    res = shopper.get(url, headers={"Range": "bytes=" + " " * 4000 + "x"})
    assert time.perf_counter() - started < 5
    assert res.status_code in (200, 206, 416)
    assert _count(shop["app"], item) <= 1


# ---- plain text: HTML tags ---------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Think positive, always.",
        "5 < 6 and 7 > 3",  # a digit after "<" is not a tag
        "I <3 this",
        "a -> b",
        "x << y",
        "<",
        ">",
        "<>",
        "< >",
        "</>",
        "Café, naïve, 日本語",
        "",
    ],
)
def test_plain_text_is_accepted(text):
    assert plain_text_problem(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "<b>bold</b>",
        "</ b>",
        "< script>alert(1)</script>",
        "<!-- comment -->",
        "<!DOCTYPE html>",
        "<A HREF=x>",
        "text <img src=x onerror=y> more",
        "<\n\tdiv\n>",
        "< / p >",
    ],
)
def test_html_is_rejected(text):
    assert plain_text_problem(text) == "HTML is not allowed. Use plain text."


def test_control_characters_are_still_rejected_first():
    assert plain_text_problem("a\x00<b>") == "Contains invalid control characters."


@pytest.mark.parametrize(
    "text, problem",
    [
        ("<" + " " * 200_000 + "x", None),  # no ">" anywhere
        ("<" + " " * 200_000 + "x>", "HTML is not allowed. Use plain text."),
        ("<a" * 100_000, None),
        ("<a" * 100_000 + ">", "HTML is not allowed. Use plain text."),
        ("< " * 100_000 + ">", None),
        ("<" * 200_000 + ">", None),
        ("<" + "/" * 200_000 + ">", None),
    ],
)
def test_hostile_plain_text_is_fast(text, problem):
    assert _timed(plain_text_problem, text) == problem
