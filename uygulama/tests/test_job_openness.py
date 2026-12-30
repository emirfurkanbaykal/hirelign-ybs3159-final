"""Closed postings are not listed: the last day to apply, the words of the page, and no listing
that nothing vouches for."""

from datetime import date

import pytest

from app.core.jobs import JobHit
from app.services.jobs.freshness import drop_stale, is_vouched_for
from app.services.jobs.links import says_closed, words_say_closed

TODAY = date(2026, 12, 22)


def hit(**fields: str) -> JobHit:
    return JobHit(title="İş Analisti", url="https://firma.example/ilan/12345", **fields)


@pytest.mark.parametrize(
    ("deadline", "kept"),
    [("2026-12-21", False), ("2026-12-22", True), ("20.11.2026", False), ("belirsiz", True)],
)
def test_a_posting_after_its_last_day_is_dropped(deadline: str, kept: bool) -> None:
    listing = hit(published="2026-12-15", deadline=deadline)
    assert bool(drop_stale([listing], 30, TODAY)) is kept


def test_the_last_day_in_the_data_of_the_page() -> None:
    assert says_closed(b'{"@type":"JobPosting","validThrough" : "2020-01-31T00:00"}')
    assert not says_closed(b'{"validThrough":"2020-01-31"} {"validThrough":"2999-01-31"}')
    assert not says_closed(b'{"validThrough":""}')


@pytest.mark.parametrize(
    "words", ["Bu ilan kapanmıştır.", "BAŞVURU SÜRESİ DOLMUŞTUR", "Applications are closed"]
)
def test_more_ways_to_say_closed(words: str) -> None:
    assert words_say_closed(words)


def test_an_unchecked_listing_without_a_date_is_not_vouched_for() -> None:
    assert not is_vouched_for(hit(), page_ok=False)
    assert is_vouched_for(hit(), page_ok=True)
    assert is_vouched_for(hit(published="2026-12-20"), page_ok=False)
