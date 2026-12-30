"""Tests for text normalization (NFC, characters, bullets)."""

import unicodedata

import pytest

from app.services.pdf.normalize import (
    BULLET,
    has_unmapped_glyphs,
    normalize_line,
    normalize_text,
    readable_char_count,
)

TURKISH = "ğĞşŞıİöÖüÜçÇ"


def test_turkish_letters_are_preserved_exactly() -> None:
    assert normalize_line(f"Çalışkan Öğrenci {TURKISH}") == f"Çalışkan Öğrenci {TURKISH}"


def test_dotted_and_dotless_i_stay_distinct() -> None:
    assert normalize_line("ıi İI") == "ıi İI"


def test_decomposed_characters_are_composed_to_nfc() -> None:
    decomposed = "I\u0307stanbul ve g\u0306\u00fc"  # İ and ğ written as base + combining mark

    result = normalize_text(decomposed)

    assert result == "İstanbul ve ğü"
    assert result == unicodedata.normalize("NFC", result)


def test_ligatures_become_plain_letters() -> None:
    assert normalize_line("\ufb01nancial o\ufb03ce \ufb02ow") == "financial office flow"


def test_invisible_and_control_characters_are_removed() -> None:
    assert normalize_text("a\u00a0b\u200bc\x00d\u00ade\x07") == "a bcde"


def test_tabs_and_unusual_spaces_become_single_spaces() -> None:
    assert normalize_line("a\t\u2003 b\u202fc   d") == "a b c d"


def test_icon_font_glyph_inside_a_line_becomes_a_space() -> None:
    assert normalize_line("Phone \uf095 +90 555") == "Phone +90 555"


@pytest.mark.parametrize("glyph", list("•▪●◦‣∙·■□▫○◆◇➢➤►▶▸▹"))
def test_bullet_glyphs_are_normalized_to_one_marker(glyph: str) -> None:
    assert normalize_line(f"{glyph} Led a team") == f"{BULLET} Led a team"
    assert normalize_line(f"{glyph}Led a team") == f"{BULLET} Led a team"


@pytest.mark.parametrize("glyph", ["\uf0b7", "\uf0a7", "\uf0d8"])
def test_icon_font_bullets_at_line_start_become_the_marker(glyph: str) -> None:
    assert normalize_line(f"{glyph} Led a team") == f"{BULLET} Led a team"
    assert normalize_line(f"{glyph}Led a team") == f"{BULLET} Led a team"


@pytest.mark.parametrize("dash", ["–", "—", "-"])
def test_dash_bullets_are_normalized_when_followed_by_space(dash: str) -> None:
    assert normalize_line(f"{dash} Led a team") == f"{BULLET} Led a team"


@pytest.mark.parametrize(
    "line",
    [
        "-5 degrees",
        "–2021",
        "2019 – 2022",
        "Python • SQL • Excel",
        "Istanbul · Turkey",
        "Well-known author",
        f"{BULLET} Already standard",
    ],
)
def test_text_that_is_not_a_leading_bullet_is_untouched(line: str) -> None:
    assert normalize_line(line) == line


@pytest.mark.parametrize(
    "line",
    ["  • İşletme  Çalışması ", "\ufb01le\u00a0name", "- Item", "\uf0b7 Task", "plain text"],
)
def test_normalization_is_idempotent(line: str) -> None:
    once = normalize_line(line)

    assert normalize_line(once) == once


def test_readable_char_count_ignores_whitespace_and_unmapped_glyph_markers() -> None:
    assert readable_char_count("ab (cid:12) c\n d") == 4
    assert readable_char_count("(cid:1)(cid:2)") == 0


def test_unmapped_glyph_markers_are_detected() -> None:
    assert has_unmapped_glyphs("hello (cid:99) world")
    assert not has_unmapped_glyphs("hello world")
