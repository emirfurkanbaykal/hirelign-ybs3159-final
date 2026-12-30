"""Tests for how dates and links are written."""

import pytest

from app.services.rendering.formatting import date_range, format_date, safe_href
from app.services.rendering.labels import LABELS


@pytest.mark.parametrize(
    ("value", "language", "expected"),
    [
        ("2022-09", "en", "Sep 2022"),
        ("2022-09", "tr", "Eyl 2022"),
        ("2022-01", "en", "Jan 2022"),
        ("2022-12", "tr", "Ara 2022"),
        ("2022", "en", "2022"),
        ("Present", "en", "Present"),
        ("Present", "tr", "Devam ediyor"),
        (" 2022-09 ", "en", "Sep 2022"),
        ("2022-13", "en", "2022-13"),
        ("2022-00", "en", "2022-00"),
        ("Spring 2022", "en", "Spring 2022"),
        ("", "en", None),
        ("   ", "en", None),
        (None, "en", None),
    ],
)
def test_a_date_is_written_in_the_language_of_the_document(
    value: str | None, language: str, expected: str | None
) -> None:
    assert format_date(value, language) == expected  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        ("2022-09", "Present", "Sep 2022 \u2013 Present"),
        ("2018-06", "2020-02", "Jun 2018 \u2013 Feb 2020"),
        ("2018-06", None, "Jun 2018 \u2013"),
        (None, "2020", "2020"),
        ("2020", "2020", "2020 \u2013 2020"),
        (None, "2016", "2016"),
        (None, None, None),
    ],
)
def test_a_range_says_which_date_is_which_in_plain_text(
    start: str | None, end: str | None, expected: str | None
) -> None:
    assert date_range(start, end, "en") == expected


@pytest.mark.parametrize(
    ("value", "href"),
    [
        ("https://github.com/x", "https://github.com/x"),
        ("http://example.com", "http://example.com"),
        ("  https://example.com  ", "https://example.com"),
        ("linkedin.com/in/x", "https://linkedin.com/in/x"),
        ("www.example.com", "https://www.example.com"),
        ("javascript:alert(1)", None),
        ("JavaScript:alert(1)", None),
        ("data:text/html;base64,AAAA", None),
        ("ftp://example.com", None),
        ("vbscript:x", None),
        ("my profile page", None),
        ("a@b.com", None),
        ("https://x.com/a b", None),
        ('https://x.com/"onmouseover=1', None),
        ("https://x.com/<b>", None),
        ("http://", None),
        ("", None),
        (None, None),
    ],
)
def test_only_safe_web_links_become_links(value: str | None, href: str | None) -> None:
    assert safe_href(value) == href


@pytest.mark.parametrize(
    ("value", "href"),
    [
        ("ayse@example.com", "mailto:ayse@example.com"),
        ("ayse.yilmaz+cv@mail.example.com", "mailto:ayse.yilmaz+cv@mail.example.com"),
        ("not an email", None),
        ("a b@c.com", None),
        ('x@y.com"><script>', None),
        ("x@y", None),
        (None, None),
    ],
)
def test_only_a_real_email_address_becomes_a_mailto_link(
    value: str | None, href: str | None
) -> None:
    assert safe_href(value, email=True) == href


def test_every_heading_exists_in_both_languages_and_is_not_empty() -> None:
    assert set(LABELS) == {"en", "tr"}
    for labels in LABELS.values():
        assert all(getattr(labels, name) for name in labels.__slots__)
    assert LABELS["en"].education == "Education" and LABELS["tr"].education == "Eğitim"


def test_the_one_date_of_a_project_stands_bare() -> None:
    assert date_range("2026-02", None, "tr", single=True) == "Şub 2026"
    assert date_range("2026-02", "Present", "tr", single=True) == "Şub 2026 \u2013 Devam ediyor"
