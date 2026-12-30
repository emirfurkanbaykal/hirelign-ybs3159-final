"""Reading order for one page: detects columns and rebuilds lines.

Pure geometry on :class:`Word` objects; no PDF library is imported here, so the
logic is tested directly with hand-made words.

How a page is read
------------------
1. Words are grouped into *rows* (words that share a vertical position, whatever
   column they are in).
2. A *gutter* is a vertical strip that (almost) no row crosses, with a substantial
   amount of text on both sides. Detection works on how many rows cross each x
   position, so a few full-width rows (a name header, a footer) do not hide it.
3. Rows that cross a gutter are *spanning* rows (read across the full width, in
   place). Runs of other rows are *column blocks*: each column is read top to
   bottom, columns from left to right.
4. If a gutter looks plausible but not clear enough, the page is read as a single
   column and a warning is returned. A page without any gutter candidate is simply
   a single-column page (no warning).
"""

import statistics
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Word:
    """A word with its position on the page (origin top-left, units in points)."""

    text: str
    x0: float
    x1: float
    top: float
    bottom: float

    @property
    def height(self) -> float:
        return max(self.bottom - self.top, 0.01)

    @property
    def x_center(self) -> float:
        return (self.x0 + self.x1) / 2


@dataclass(frozen=True, slots=True)
class LayoutConfig:
    """Thresholds of the column detection (tuned on typical CV layouts).

    Attributes:
        min_words: Pages with fewer words are always read as one column.
        min_rows: Pages with fewer rows are always read as one column.
        search_margin: Share of the page width at each side excluded from the gutter search.
        min_gutter_pt: Minimum gutter width in points.
        strict_crossing_max: Largest share of rows allowed to cross a clear gutter.
        strict_side_min: Smallest share of words each side of a clear gutter must hold.
        weak_crossing_max: Same, for a gutter that is only plausible (warning case).
        weak_side_min: Same, for a plausible gutter.
        min_region_share: Smallest share of words a column must hold.
        spanning_warning_ratio: Warn when more than this share of rows cross a gutter.
    """

    min_words: int = 30
    min_rows: int = 6
    search_margin: float = 0.12
    min_gutter_pt: float = 10.0
    strict_crossing_max: float = 0.30
    strict_side_min: float = 0.15
    weak_crossing_max: float = 0.50
    weak_side_min: float = 0.05
    min_region_share: float = 0.08
    spanning_warning_ratio: float = 0.15


@dataclass(frozen=True, slots=True)
class PageReading:
    """Lines of a page in reading order plus notes about uncertain parts."""

    lines: list[str]
    warnings: list[str]


@dataclass(frozen=True, slots=True)
class _Gutter:
    x0: float
    x1: float

    @property
    def center(self) -> float:
        return (self.x0 + self.x1) / 2

    def crossed_by(self, word: Word) -> bool:
        return word.x1 > self.x0 and word.x0 < self.x1


def read_page(
    words: Sequence[Word],
    *,
    page_x0: float,
    page_width: float,
    config: LayoutConfig | None = None,
) -> PageReading:
    """Return the page's text lines in natural reading order.

    Args:
        words: All words of the page.
        page_x0: Left edge of the page in the words' coordinate system.
        page_width: Page width in points.
        config: Detection thresholds; defaults are used when omitted.
    """
    cfg = config or LayoutConfig()
    if not words:
        return PageReading(lines=[], warnings=[])

    rows = _cluster_rows(words)
    if len(words) < cfg.min_words or len(rows) < cfg.min_rows:
        return PageReading(lines=_lines_from_rows(rows), warnings=[])

    gutters = _find_gutters(rows, words, page_x0, page_width, cfg, strict=True)
    gutters = _drop_thin_columns(gutters, words, cfg)
    if gutters:
        return _read_with_gutters(rows, gutters, cfg)

    warnings: list[str] = []
    if _find_gutters(rows, words, page_x0, page_width, cfg, strict=False):
        warnings.append(
            "A multi-column layout may be present but was not clearly detected; "
            "the page was read as a single column and the reading order may be inaccurate."
        )
    return PageReading(lines=_lines_from_rows(rows), warnings=warnings)


# --- rows and lines ---------------------------------------------------------------


def _cluster_rows(words: Sequence[Word]) -> list[list[Word]]:
    """Group words that share a vertical position into rows (top to bottom)."""
    rows: list[list[Word]] = []
    extents: list[list[float]] = []  # [top, bottom] of each row
    for word in sorted(words, key=lambda w: (w.top, w.x0)):
        placed = False
        for index in range(len(rows) - 1, max(len(rows) - 8, -1), -1):
            top, bottom = extents[index]
            overlap = min(bottom, word.bottom) - max(top, word.top)
            if overlap > 0.5 * min(bottom - top, word.height):
                rows[index].append(word)
                extents[index] = [min(top, word.top), max(bottom, word.bottom)]
                placed = True
                break
        if not placed:
            rows.append([word])
            extents.append([word.top, word.bottom])
    order = sorted(range(len(rows)), key=lambda i: extents[i][0])
    return [sorted(rows[i], key=lambda w: w.x0) for i in order]


def _lines_from_rows(rows: Sequence[Sequence[Word]]) -> list[str]:
    return [" ".join(word.text for word in row) for row in rows]


def _lines_from_words(words: Sequence[Word]) -> list[str]:
    return _lines_from_rows(_cluster_rows(words)) if words else []


# --- gutter detection -------------------------------------------------------------


def _find_gutters(
    rows: Sequence[Sequence[Word]],
    words: Sequence[Word],
    page_x0: float,
    page_width: float,
    cfg: LayoutConfig,
    *,
    strict: bool,
) -> list[_Gutter]:
    crossing_max = cfg.strict_crossing_max if strict else cfg.weak_crossing_max
    side_min = cfg.strict_side_min if strict else cfg.weak_side_min
    row_count = len(rows)

    low = page_x0 + cfg.search_margin * page_width
    high = page_x0 + (1 - cfg.search_margin) * page_width
    bins = int(high - low) + 1
    coverage = [0] * bins
    for row in rows:
        covered = [False] * bins
        for word in row:
            start = max(int(word.x0 - low), 0)
            end = min(int(word.x1 - low), bins - 1)
            for index in range(start, end + 1):
                covered[index] = True
        for index, flag in enumerate(covered):
            coverage[index] += flag

    limit = crossing_max * row_count
    gutters: list[_Gutter] = []
    index = 0
    while index < bins:
        if coverage[index] > limit:
            index += 1
            continue
        end = index
        while end + 1 < bins and coverage[end + 1] <= limit:
            end += 1
        refined = (
            _snap_to_text(rows, core, cfg)
            for core in _candidate_cores(coverage, index, end, low, row_count, cfg)
        )
        passing = [
            gutter
            for gutter in refined
            if gutter is not None and _has_text_on_both_sides(rows, gutter, crossing_max, side_min)
        ]
        if passing:
            gutters.append(max(passing, key=lambda gutter: gutter.x1 - gutter.x0))
        index = end + 1
    return gutters


def _candidate_cores(
    coverage: list[int], start: int, end: int, low: float, row_count: int, cfg: LayoutConfig
) -> list[_Gutter]:
    """Trim a free run to its emptiest part, trying more than one reference level.

    Ragged column edges fade into a run, so the run is trimmed to the bins that are
    about as empty as a *reference level*. No single level fits every page:

    * the **minimum** works when the gutter is clean, but a single gap between two
      words of a full-width row (the header) would pull it down to zero;
    * the **median** is robust against such gaps, but on a page whose second column
      is sparse it stretches the gutter into that column.

    Both are tried; the caller keeps the widest candidate that passes its checks.
    """
    values = coverage[start : end + 1]
    slack = max(1.0, 0.05 * row_count)
    levels = {min(values), statistics.median(values)}
    cores: list[_Gutter] = []
    for level in sorted(levels):
        allowed = level + slack
        best: tuple[int, int] | None = None
        run_start: int | None = None
        for index in range(start, end + 2):
            inside = index <= end and coverage[index] <= allowed
            if inside and run_start is None:
                run_start = index
            elif not inside and run_start is not None:
                if best is None or index - run_start > best[1] - best[0]:
                    best = (run_start, index)
                run_start = None
        if best is not None and best[1] - best[0] >= cfg.min_gutter_pt:
            cores.append(_Gutter(x0=low + best[0], x1=low + best[1]))
    return cores


def _snap_to_text(
    rows: Sequence[Sequence[Word]], core: _Gutter, cfg: LayoutConfig
) -> _Gutter | None:
    """Move the edges of a coarse gutter onto the real text edges.

    The coarse estimate tolerates a few rows, so a single long line of the left column
    can reach into it. Such a line is *not* a line that crosses the gutter, and it must
    not be treated as one. The gutter is therefore re-measured: rows with a word on the
    gutter's center line really do cross it (a header, a footer) and are ignored; for
    all other rows, the right-most end of the words on the left and the left-most start
    of the words on the right become the gutter edges.

    Returns ``None`` if no gutter of at least ``min_gutter_pt`` remains.
    """
    center = core.center
    left_edge: float | None = None
    right_edge: float | None = None
    for row in rows:
        if any(word.x0 < center < word.x1 for word in row):
            continue  # a full-width row
        for word in row:
            if word.x_center < center:
                left_edge = word.x1 if left_edge is None else max(left_edge, word.x1)
            else:
                right_edge = word.x0 if right_edge is None else min(right_edge, word.x0)
    if left_edge is None or right_edge is None or right_edge - left_edge < cfg.min_gutter_pt:
        return None
    return _Gutter(x0=left_edge, x1=right_edge)


def _has_text_on_both_sides(
    rows: Sequence[Sequence[Word]], gutter: _Gutter, crossing_max: float, side_min: float
) -> bool:
    free_rows = [row for row in rows if not any(gutter.crossed_by(word) for word in row)]
    if len(rows) - len(free_rows) > crossing_max * len(rows):
        return False
    words = [word for row in free_rows for word in row]
    if not words:
        return False
    left = sum(1 for word in words if word.x1 <= gutter.x0)
    right = sum(1 for word in words if word.x0 >= gutter.x1)
    return left / len(words) >= side_min and right / len(words) >= side_min


def _drop_thin_columns(
    gutters: list[_Gutter], words: Sequence[Word], cfg: LayoutConfig
) -> list[_Gutter]:
    """Remove gutters that would create a column with almost no text."""
    kept = list(gutters)
    while kept:
        bounds = [gutter.center for gutter in kept]
        shares = [0] * (len(bounds) + 1)
        for word in words:
            shares[sum(1 for bound in bounds if bound < word.x_center)] += 1
        thin = next(
            (i for i, count in enumerate(shares) if count / len(words) < cfg.min_region_share),
            None,
        )
        if thin is None:
            break
        del kept[thin - 1 if thin > 0 else 0]
    return kept


# --- reading with columns ---------------------------------------------------------


def _read_with_gutters(
    rows: Sequence[Sequence[Word]], gutters: Sequence[_Gutter], cfg: LayoutConfig
) -> PageReading:
    bounds = [gutter.center for gutter in gutters]
    column_count = len(bounds) + 1

    def is_spanning(row: Sequence[Word]) -> bool:
        return any(gutter.crossed_by(word) for gutter in gutters for word in row)

    blocks: list[tuple[bool, list[Sequence[Word]]]] = []
    for row in rows:
        spanning = is_spanning(row)
        if blocks and blocks[-1][0] == spanning:
            blocks[-1][1].append(row)
        else:
            blocks.append((spanning, [row]))

    lines: list[str] = []
    for spanning, block_rows in blocks:
        block_words = [word for row in block_rows for word in row]
        if spanning:
            lines.extend(_lines_from_words(block_words))
            continue
        for column in range(column_count):
            in_column = [
                word
                for word in block_words
                if sum(1 for bound in bounds if bound < word.x_center) == column
            ]
            lines.extend(_lines_from_words(in_column))

    warnings: list[str] = []
    spanning_rows = sum(len(block_rows) for spanning, block_rows in blocks if spanning)
    if spanning_rows / len(rows) > cfg.spanning_warning_ratio:
        warnings.append(
            f"{spanning_rows} of {len(rows)} lines cross the column boundary and were read "
            "across the full width; the reading order may be inaccurate."
        )
    return PageReading(lines=lines, warnings=warnings)
