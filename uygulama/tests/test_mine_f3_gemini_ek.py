"""Gemini review of ET-2b: the cut of the not-scored lines is cut between words, never blank."""

from app.schemas.mine import MAX_MINE_TEXT_CHARS
from app.services.match.mine import _texts


def test_long_line_is_cut_between_words_with_ellipsis() -> None:
    line = " ".join(["kelime"] * 40)
    [out] = _texts([line])
    assert len(out) <= MAX_MINE_TEXT_CHARS
    assert out.endswith("…")
    assert out[:-1].rstrip().split(" ")[-1] == "kelime"


def test_leading_spaces_do_not_make_a_blank_line() -> None:
    [out] = _texts([" " * 130 + "Power BI deneyimi"])
    assert out == "Power BI deneyimi"


def test_blank_items_are_dropped_and_short_lines_stay() -> None:
    assert _texts(["  ", "Kısa satır"]) == ["Kısa satır"]


def test_one_long_word_is_still_cut_to_the_limit() -> None:
    [out] = _texts(["x" * 300])
    assert 0 < len(out) <= MAX_MINE_TEXT_CHARS
