"""Tests for the shared text helper ``fold``."""

import pytest

from app.core.text import fold


def test_fold_ignores_case_and_all_whitespace() -> None:
    assert fold("  Hello\n  WORLD\t ") == "hello world"


def test_fold_treats_turkish_capitals_consistently() -> None:
    assert fold("İSTANBUL ÇALIŞMA") == fold("İstanbul Çalışma")
    assert fold("ÖRNEK TEKNOLOJİ A.Ş.") == fold("Örnek Teknoloji A.Ş.")


def test_fold_treats_dotted_and_dotless_i_as_one_letter() -> None:
    assert fold("ISTANBUL") == fold("İstanbul") == fold("ıstanbul")
    assert fold("Information") == fold("INFORMATION")
    assert fold("ISPARTA ılık") == fold("Isparta ILIK") == "isparta ilik"


def test_fold_still_tells_other_letters_apart() -> None:
    assert fold("çalışma") != fold("calisma")
    assert fold("ğ") != fold("g")
    assert fold("ş") != fold("s")


@pytest.mark.parametrize(
    ("raw", "folded"),
    [
        ("", ""),
        ("   \n\t ", ""),
        ("ﬁle", "file"),  # ligature: NFKC
        ("Ｐython", "python"),  # full-width letter: NFKC
        ("İ", "i"),
        ("I", "i"),
    ],
)
def test_fold_normalizes_unicode_forms(raw: str, folded: str) -> None:
    assert fold(raw) == folded


def test_fold_is_idempotent() -> None:
    once = fold("  İş  Hukuku\n")

    assert fold(once) == once == "iş hukuku"
