"""A search for one province keeps no listing that is clearly in another one."""

import pytest

from app.core.jobs import JobHit
from app.services.jobs.places import drop_other_places, fold, provinces_in


def hit(n: int, place: str | None, mode: str | None = None) -> JobHit:
    return JobHit(
        title=f"Dev {n}", url=f"https://jobs.example.com/{n}", place=place, work_mode=mode,
        source="web_search",
    )  # fmt: skip


def urls(hits: list[JobHit]) -> list[str]:
    return [h.url.rsplit("/", 1)[1] for h in hits]


def test_the_turkish_i_and_accents_do_not_matter() -> None:
    assert fold("İSTANBUL") == fold("Istanbul") == fold("istanbul") == "istanbul"
    assert provinces_in("Şanlıurfa, Türkiye") == {"sanliurfa"}
    assert provinces_in("Kadıköy / İstanbul") == {"istanbul"}
    assert provinces_in("Remote") == set()


def test_a_search_for_istanbul_drops_bursa_and_keeps_what_it_cannot_judge() -> None:
    hits = [
        hit(1, "İstanbul, Türkiye"),
        hit(2, "Bursa"),
        hit(3, "Nilüfer, Bursa, Türkiye"),
        hit(4, None),  # no place: kept
        hit(5, "Kadıköy"),  # a district alone: kept
        hit(6, "Ankara", "remote"),  # remote: kept wherever it says it is
        hit(7, "Uzaktan"),
        hit(8, "Türkiye"),  # a country: kept
        hit(9, "Bursa / İstanbul"),  # names both: kept
    ]

    assert urls(drop_other_places(hits, "İstanbul")) == ["1", "4", "5", "6", "7", "8", "9"]


@pytest.mark.parametrize("asked", ["Türkiye", "Turkey", "Kadıköy", "", None, "Berlin"])
def test_a_place_that_is_not_a_province_judges_nothing(asked: str | None) -> None:
    hits = [hit(1, "Bursa"), hit(2, "İzmir")]

    assert urls(drop_other_places(hits, asked)) == ["1", "2"]


def test_a_word_inside_another_word_is_not_a_province() -> None:
    assert provinces_in("Ivan Plaza, Vancouver") == set()  # "van" is only a part of those words
    assert provinces_in("Van") == {"van"}


def test_there_are_81_provinces() -> None:
    from app.services.jobs.places import PROVINCES

    assert len(PROVINCES) == 81
