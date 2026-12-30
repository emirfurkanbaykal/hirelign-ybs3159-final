"""Tests for column detection and reading order, using hand-made word positions."""

import random

from app.services.pdf.layout import LayoutConfig, Word, read_page

PAGE_WIDTH = 595.0
WORD_WIDTH = 44.0
GAP = 4.0
HEIGHT = 10.0
ROW_STEP = 14.0


def line_words(label: str, count: int, x_start: float, top: float) -> list[Word]:
    words: list[Word] = []
    x = x_start
    for index in range(count):
        words.append(Word(f"{label}{index}", x, x + WORD_WIDTH, top, top + HEIGHT))
        x += WORD_WIDTH + GAP
    return words


def page(
    rows: int = 20,
    *,
    left_x: float = 72,
    right_x: float = 330,
    header_rows: int = 0,
    left_words: int = 5,
    right_words: int = 5,
    right_offset: float = 0,
) -> list[Word]:
    words: list[Word] = []
    top = 60.0
    for index in range(header_rows):
        words += line_words(f"H{index}_", 11, 72, top)
        top += ROW_STEP
    top += 10
    for index in range(rows):
        words += line_words(f"L{index:02d}_", left_words, left_x, top)
        words += line_words(f"R{index:02d}_", right_words, right_x, top + right_offset)
        top += ROW_STEP
    return words


def read(words: list[Word], config: LayoutConfig | None = None) -> tuple[list[str], list[str]]:
    reading = read_page(words, page_x0=0, page_width=PAGE_WIDTH, config=config)
    return reading.lines, reading.warnings


def first_tokens(lines: list[str]) -> list[str]:
    return [line.split()[0] for line in lines]


def test_empty_page_has_no_lines() -> None:
    assert read([]) == ([], [])


def test_two_columns_are_read_one_after_the_other() -> None:
    lines, warnings = read(page())

    tokens = first_tokens(lines)
    assert tokens == [f"L{i:02d}_0" for i in range(20)] + [f"R{i:02d}_0" for i in range(20)]
    assert warnings == []


def test_no_line_mixes_words_of_both_columns() -> None:
    lines, _ = read(page())

    for line in lines:
        labels = {word[0] for word in line.split()}
        assert len(labels) == 1


def test_columns_with_different_baselines_are_still_separated() -> None:
    lines, warnings = read(page(right_offset=5))

    tokens = first_tokens(lines)
    assert tokens[:20] == [f"L{i:02d}_0" for i in range(20)]
    assert tokens[20:] == [f"R{i:02d}_0" for i in range(20)]
    assert warnings == []


def test_full_width_header_is_read_first_then_the_columns() -> None:
    lines, warnings = read(page(header_rows=3))

    tokens = first_tokens(lines)
    assert [token[:2] for token in tokens[:3]] == ["H0", "H1", "H2"]
    assert len(lines) == 3 + 40
    body = tokens[3:]
    assert body[:20] == [f"L{i:02d}_0" for i in range(20)]
    assert body[20:] == [f"R{i:02d}_0" for i in range(20)]
    assert warnings == []


def test_narrow_sidebar_next_to_a_wide_column() -> None:
    lines, warnings = read(page(left_x=40, right_x=190, left_words=2, right_words=7))

    tokens = first_tokens(lines)
    assert tokens[:20] == [f"L{i:02d}_0" for i in range(20)]
    assert tokens[20:] == [f"R{i:02d}_0" for i in range(20)]
    assert warnings == []


def test_three_columns_are_read_left_to_right() -> None:
    words: list[Word] = []
    top = 60.0
    for index in range(20):
        words += line_words(f"A{index:02d}_", 3, 50, top)
        words += line_words(f"B{index:02d}_", 3, 230, top)
        words += line_words(f"C{index:02d}_", 3, 410, top)
        top += ROW_STEP

    lines, _ = read(words)

    tokens = first_tokens(lines)
    assert [t[0] for t in tokens] == ["A"] * 20 + ["B"] * 20 + ["C"] * 20


def test_ragged_single_column_is_not_split() -> None:
    rng = random.Random(1)
    words: list[Word] = []
    top = 60.0
    for index in range(40):
        words += line_words(f"S{index:02d}_", rng.choice([2, 3, 5, 8, 10, 11]), 72, top)
        top += ROW_STEP

    lines, warnings = read(words)

    assert first_tokens(lines) == [f"S{i:02d}_0" for i in range(40)]
    assert warnings == []


def test_words_inside_a_line_are_ordered_left_to_right() -> None:
    words = list(reversed(line_words("W", 6, 72, 100)))

    lines, _ = read(words)

    assert lines == ["W0 W1 W2 W3 W4 W5"]


def test_page_with_few_words_is_read_as_one_column_without_warning() -> None:
    words = line_words("L", 4, 72, 100) + line_words("R", 4, 330, 100)

    lines, warnings = read(words)

    assert lines == ["L0 L1 L2 L3 R0 R1 R2 R3"]
    assert warnings == []


def test_sparse_second_column_gives_a_warning_and_single_column_reading() -> None:
    words: list[Word] = []
    top = 60.0
    for index in range(40):
        words += line_words(f"L{index:02d}_", 5, 72, top)
        if index < 4:
            words += line_words(f"R{index:02d}_", 4, 340, top)
        top += ROW_STEP

    lines, warnings = read(words)

    assert len(lines) == 40
    assert len(warnings) == 1
    assert "not clearly detected" in warnings[0]


def test_many_lines_crossing_the_gutter_give_a_warning() -> None:
    words = page(rows=40)
    top = 60.0 + 40 * ROW_STEP + 20
    for index in range(8):  # 8 of 48 rows (16.7 %) run across the whole width
        words += line_words(f"X{index}_", 11, 72, top)
        top += ROW_STEP

    lines, warnings = read(words)

    assert len(lines) > 0
    assert any("cross the column boundary" in warning for warning in warnings)


def test_gutter_creating_a_thin_column_is_dropped() -> None:
    strict_regions = LayoutConfig(min_region_share=0.6)

    lines, _ = read(page(), strict_regions)

    assert len(lines) == 20  # read as one column: left and right words share a line


def test_one_long_line_in_a_column_does_not_break_the_column_blocks() -> None:
    """Regression: a single wide line reaching toward the gutter is not a full-width line."""
    words: list[Word] = []
    top = 60.0
    for index in range(20):
        if index == 7:  # five wide words: ends at x=318, still left of the gutter center (324)
            x = 72.0
            for word_index in range(5):
                words.append(Word(f"L{index:02d}_{word_index}", x, x + 46, top, top + HEIGHT))
                x += 50
        else:
            words += line_words(f"L{index:02d}_", 5, 72, top)
        words += line_words(f"R{index:02d}_", 5, 330, top)
        top += ROW_STEP

    lines, warnings = read(words)

    tokens = first_tokens(lines)
    assert tokens[:20] == [f"L{i:02d}_0" for i in range(20)]
    assert tokens[20:] == [f"R{i:02d}_0" for i in range(20)]
    assert warnings == []
