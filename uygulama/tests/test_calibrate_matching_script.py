"""Tests for scripts/calibrate_matching.py: the threshold maths and the report."""

import pytest

from app.services.embeddings import EmbeddingCache, EmbeddingService
from scripts import calibrate_matching as calibrate
from scripts.calibrate_matching import (
    DISTINCT_SKILL_PAIRS,
    SAME_SKILL_PAIRS,
    evaluate_thresholds,
    pair_similarities,
    recommend_threshold,
    render,
)
from tests.embedding_fakes import FakeEmbeddingProvider, ToyMultilingualEmbedder

pytestmark = pytest.mark.anyio


def test_the_threshold_goes_into_the_gap_between_the_groups() -> None:
    advice = recommend_threshold([0.91, 0.88, 0.95], [0.62, 0.7, 0.55])

    assert advice.separated and advice.threshold == pytest.approx((0.88 + 0.7) / 2, abs=1e-3)
    assert (advice.lowest_synonym, advice.highest_look_alike) == (0.88, 0.7)
    assert 0.7 < advice.threshold < 0.88


def test_overlapping_groups_get_the_threshold_with_the_fewest_mistakes() -> None:
    synonyms = [0.9, 0.85, 0.8, 0.6]  # 0.6 is a synonym below the look-alikes
    look_alikes = [0.7, 0.65, 0.5, 0.4]

    advice = recommend_threshold(synonyms, look_alikes)

    assert not advice.separated and "OVERLAP" in advice.note
    assert advice.threshold == 0.8  # 3 synonyms in, every look-alike out: one mistake only


def test_on_equal_mistakes_the_stricter_threshold_wins() -> None:
    advice = recommend_threshold([0.9, 0.5], [0.7, 0.3])

    assert advice.threshold >= 0.7


@pytest.mark.parametrize(("synonyms", "look_alikes"), [([], [0.5]), ([0.5], []), ([], [])])
def test_both_groups_are_needed(synonyms: list[float], look_alikes: list[float]) -> None:
    with pytest.raises(ValueError, match="at least one"):
        recommend_threshold(synonyms, look_alikes)


def test_the_sweep_counts_matches_misses_and_mistakes_per_threshold() -> None:
    rows = evaluate_thresholds([0.9, 0.8, 0.6], [0.7, 0.5], thresholds=[0.5, 0.75, 0.95])

    assert [(r.matched_synonyms, r.missed_synonyms, r.false_matches) for r in rows] == [
        (3, 0, 2),
        (2, 1, 0),
        (0, 3, 0),
    ]
    assert rows[1].precision == 1.0 and rows[1].recall == pytest.approx(2 / 3)
    assert rows[0].precision == pytest.approx(3 / 5)
    assert rows[2].precision == 1.0 and rows[2].recall == 0.0  # nothing predicted: no false claims


def test_the_threshold_is_inclusive() -> None:
    [row] = evaluate_thresholds([0.8], [0.8], thresholds=[0.8])

    assert (row.matched_synonyms, row.false_matches) == (1, 1)


async def test_pair_similarities_are_measured_in_one_batch() -> None:
    provider = FakeEmbeddingProvider(
        {"a": [1.0, 0.0], "b": [1.0, 0.0], "c": [1.0, 0.0], "d": [0.0, 1.0], "e": [0.6, 0.8]}
    )

    scores = await pair_similarities(
        EmbeddingService(provider, EmbeddingCache(10)), [("a", "b"), ("c", "d"), ("a", "e")]
    )

    assert scores == [1.0, 0.0, 0.6]
    assert len(provider.calls) == 1


async def test_the_pair_lists_hold_real_pairs_and_measure_with_the_toy_model() -> None:
    service = EmbeddingService(ToyMultilingualEmbedder(), EmbeddingCache(1000))

    same = await pair_similarities(service, SAME_SKILL_PAIRS)
    distinct = await pair_similarities(service, DISTINCT_SKILL_PAIRS)

    assert len(same) == len(SAME_SKILL_PAIRS) >= 15
    assert len(distinct) == len(DISTINCT_SKILL_PAIRS) >= 15
    assert all(0.0 <= value <= 1.0 for value in same + distinct)


def test_no_pair_is_listed_twice_or_in_both_groups() -> None:
    same = {frozenset(pair) for pair in SAME_SKILL_PAIRS}
    distinct = {frozenset(pair) for pair in DISTINCT_SKILL_PAIRS}

    assert len(same) == len(SAME_SKILL_PAIRS) and len(distinct) == len(DISTINCT_SKILL_PAIRS)
    assert not same & distinct
    assert all(first != second for first, second in (*SAME_SKILL_PAIRS, *DISTINCT_SKILL_PAIRS))


def test_the_report_names_the_pairs_the_gap_and_the_value_to_set() -> None:
    same = (("veri", "data"), ("ekip", "team"))
    distinct = (("python", "java"),)

    text = "\n".join(render(same, [0.9, 0.8], distinct, [0.6], configured=0.85))

    assert "0.800  ekip  =  team" in text and "0.900  veri  =  data" in text
    assert "0.600  python  !=  java" in text
    assert "Gap:" in text and "+0.200" in text
    assert "Threshold sweep:" in text
    assert "SEMANTIC_MATCH_THRESHOLD=0.7   (now: 0.85)" in text
    assert text.index("0.800  ekip") < text.index("0.900  veri")  # weakest synonym first


@pytest.mark.usefixtures("no_local_env")
def test_without_a_key_the_script_explains_what_is_missing(
    capsys: pytest.CaptureFixture[str], settings: object
) -> None:
    code = calibrate.main([])

    assert code == 1
    assert "OPENAI_API_KEY" in capsys.readouterr().out
