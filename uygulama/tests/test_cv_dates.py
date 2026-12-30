"""Tests for the lenient date normalization used by the CV schema."""

import pytest

from app.schemas.cv_dates import PRESENT, normalize_date


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # year only
        ("2020", "2020"),
        (" 2020 ", "2020"),
        # ISO-like year-month
        ("2020-01", "2020-01"),
        ("2020-1", "2020-01"),
        ("2020/01", "2020-01"),
        ("2020.1", "2020-01"),
        # month first
        ("01/2020", "2020-01"),
        ("1/2020", "2020-01"),
        ("12-2019", "2019-12"),
        ("03.2022", "2022-03"),
        # English month names
        ("Jan 2020", "2020-01"),
        ("January 2020", "2020-01"),
        ("JANUARY, 2020", "2020-01"),
        ("Sept 2018", "2018-09"),
        ("sep. 2018", "2018-09"),
        ("December 1999", "1999-12"),
        ("2020 March", "2020-03"),
        # Turkish month names (including capital İ / dotless ı forms)
        ("Ocak 2020", "2020-01"),
        ("OCAK 2020", "2020-01"),
        ("Şubat 2019", "2019-02"),
        ("Mayıs 2018", "2018-05"),
        ("MAYIS 2018", "2018-05"),
        ("Ağustos 2017", "2017-08"),
        ("Eylül 2016", "2016-09"),
        ("EKİM 2015", "2015-10"),
        ("Kasım 2014", "2014-11"),
        ("KASIM 2014", "2014-11"),
        ("Aralık 2013", "2013-12"),
        ("2020 Ocak", "2020-01"),
        ("Haz 2021", "2021-06"),
    ],
)
def test_recognized_dates_are_standardized(raw: str, expected: str) -> None:
    assert normalize_date(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "Present",
        "present",
        "PRESENT",
        "Current",
        "currently",
        "Ongoing",
        "to date",
        "Now",
        "present.",
        "Devam ediyor",
        "DEVAM EDİYOR",
        "Devam Etmekte",
        "Halen",
        "HALEN",
        "Günümüz",
        "GÜNÜMÜZ",
        "Şu an",
        "  Present  ",
    ],
)
def test_ongoing_markers_become_present(raw: str) -> None:
    assert normalize_date(raw) == PRESENT == "Present"


@pytest.mark.parametrize(
    "raw",
    [
        "Spring 2020",
        "Q1 2021",
        "2019 - 2021",
        "2020-01-15",
        "13/2020",
        "00/2020",
        "2020-13",
        "1850",
        "2200",
        "Sometime in 2020",
        "Foo 2020",
        "summer",
    ],
)
def test_unrecognized_dates_are_kept_exactly_as_written(raw: str) -> None:
    assert normalize_date(raw) == raw


@pytest.mark.parametrize("blank", ["", "   ", "\t\n"])
def test_blank_text_means_not_stated(blank: str) -> None:
    assert normalize_date(blank) is None


def test_none_stays_none() -> None:
    assert normalize_date(None) is None


@pytest.mark.parametrize("value", [2020, 2020.5, True, ["2020"], {"year": 2020}])
def test_non_strings_pass_through_so_type_validation_can_reject_them(value: object) -> None:
    assert normalize_date(value) is value


def test_normalization_is_idempotent() -> None:
    for raw in ["Jan 2020", "Ocak 2020", "Present", "Devam ediyor", "Spring 2020", "2020"]:
        once = normalize_date(raw)
        assert normalize_date(once) == once


def test_month_names_never_raise_on_odd_input() -> None:
    for raw in ["İİİ 2020", "ı 2020", "2020 ğğ", "😀 2020", "٢٠٢٠", "Jan" * 500]:
        assert isinstance(normalize_date(raw), str)
