"""Tests for the semantic matcher (S2-4): similarity of single requirement and CV item pairs.

The unit tests use a scripted provider and a toy multilingual model, so they prove the *pipeline*:
exact matches need no embedding, each requirement takes its best CV item, the threshold decides,
different known skills never match, and everything is one batched, vectorized computation. How
well the real embedding model separates synonyms from look-alikes is measured by the live test
and by ``scripts/calibrate_matching.py``.
"""

import ast
import time
from pathlib import Path

import pytest

from app.core.matching import RequirementMatcher
from app.core.text import fold
from app.schemas.skill import Skill
from app.services.embeddings import EmbeddingCache, EmbeddingService, SemanticMatcher
from app.services.skills import SkillDictionary
from tests.embedding_fakes import FakeEmbeddingProvider, ToyMultilingualEmbedder

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).resolve().parent.parent


def skill(original: str, canonical: str | None = None) -> Skill:
    """A skill as the normalizer makes it: known ones have a standard form, else the folded text."""
    resolution = "dictionary" if canonical else "unchanged"
    return Skill(original=original, canonical=canonical or fold(original), resolution=resolution)


def matcher(provider: object, *, threshold: float = 0.85, **options: object) -> SemanticMatcher:
    service = EmbeddingService(provider, EmbeddingCache(1000))  # type: ignore[arg-type]
    return SemanticMatcher(service, threshold=threshold, **options)  # type: ignore[arg-type]


# === exact matches are free ===========================================================


async def test_the_same_canonical_form_is_an_exact_match_without_any_embedding() -> None:
    provider = FakeEmbeddingProvider()  # asked for a vector it would fail the test
    requirement = skill("K8s", "kubernetes")

    [result] = await matcher(provider).match(
        [requirement], [skill("Python", "python"), skill("Kubernetes", "kubernetes")]
    )

    assert (result.method, result.status, result.similarity) == ("exact", "matched", 1.0)
    assert result.candidate is not None and result.candidate.original == "Kubernetes"
    assert result.requirement is requirement
    assert provider.calls == []


async def test_with_several_equal_forms_the_first_candidate_is_reported() -> None:
    [result] = await matcher(FakeEmbeddingProvider()).match(
        [skill("JS", "javascript")], [skill("Javascript", "javascript"), skill("JS", "javascript")]
    )

    assert result.candidate is not None and result.candidate.original == "Javascript"


async def test_identical_vectors_give_a_similarity_of_one() -> None:
    provider = FakeEmbeddingProvider({"alpha topic": [1.0, 0.0], "beta topic": [1.0, 0.0]})

    [result] = await matcher(provider, threshold=1.0).match(
        [skill("alpha topic")], [skill("beta topic")]
    )

    assert (result.similarity, result.status, result.method) == (1.0, "matched", "semantic")


# === cross-language matching (TR <-> EN) ==============================================


async def test_an_english_requirement_finds_its_turkish_counterpart() -> None:
    [result] = await matcher(ToyMultilingualEmbedder()).match(
        [skill("Data Preprocessing")], [skill("Acme Tool"), skill("Veri Ön İşleme")]
    )

    assert result.status == "matched" and result.method == "semantic"
    assert result.candidate is not None and result.candidate.original == "Veri Ön İşleme"
    assert 0.85 <= result.similarity <= 1.0


async def test_a_turkish_requirement_finds_its_english_counterpart() -> None:
    [result] = await matcher(ToyMultilingualEmbedder()).match(
        [skill("Yapay Zeka Uygulamaları")],
        [skill("Zeta Tool"), skill("Artificial Intelligence Applications")],
    )

    assert result.status == "matched"
    assert (
        result.candidate is not None
        and result.candidate.original == "Artificial Intelligence Applications"
    )


async def test_among_several_translations_the_closest_one_is_chosen() -> None:
    [result] = await matcher(ToyMultilingualEmbedder()).match(
        [skill("Data Preprocessing")],
        [skill("Veri Temizleme ve Hazırlama"), skill("Veri Ön İşleme")],
    )

    assert result.candidate is not None and result.candidate.original == "Veri Ön İşleme"
    assert result.similarity > 0.9


async def test_an_unrelated_skill_in_another_language_does_not_match() -> None:
    [result] = await matcher(ToyMultilingualEmbedder()).match(
        [skill("Data Preprocessing")], [skill("Muhasebe Raporlama"), skill("Lojistik Planlama")]
    )

    assert result.status == "missing" and result.similarity < 0.5


# === distinct technologies must not match =============================================


async def test_two_programming_languages_do_not_match_even_though_they_are_alike() -> None:
    [result] = await matcher(ToyMultilingualEmbedder()).match(
        [skill("Python", "python")], [skill("Java", "java")]
    )

    assert result.status == "missing" and result.similarity < 0.85  # they share the category only


async def test_different_known_skills_never_match_however_close_their_vectors_are() -> None:
    provider = FakeEmbeddingProvider({"python": [1.0, 0.0], "java": [0.99, 0.141]})  # cosine 0.99

    [result] = await matcher(provider).match([skill("Python", "python")], [skill("Java", "java")])

    assert result.status == "missing" and result.method == "none"
    assert result.candidate is None and result.similarity == 0.0


@pytest.mark.parametrize(
    ("left", "right"),
    [("react", "angular"), ("machine learning", "data science"), ("python", "java")],
)
async def test_the_guard_covers_technologies_and_general_skills_alike(
    left: str, right: str
) -> None:
    results = await matcher(ToyMultilingualEmbedder(), threshold=0.5).match(
        [skill(left, left)], [skill(right, right)]
    )

    assert results[0].status == "missing"  # even with a low threshold


async def test_with_the_guard_off_the_embedding_decides_alone() -> None:
    provider = FakeEmbeddingProvider({"python": [1.0, 0.0], "java": [0.99, 0.141]})

    [result] = await matcher(provider, keep_known_skills_apart=False).match(
        [skill("Python", "python")], [skill("Java", "java")]
    )

    assert result.status == "matched" and result.similarity == pytest.approx(0.99, abs=1e-3)


async def test_names_the_dictionary_does_not_know_are_decided_by_the_threshold_alone() -> None:
    results = await matcher(ToyMultilingualEmbedder()).match(
        [skill("Acme UI Kit")], [skill("Zeta UI Kit")]
    )

    assert results[0].status == "matched" and results[0].similarity > 0.9


async def test_a_known_skill_can_still_match_an_unknown_name() -> None:
    [result] = await matcher(ToyMultilingualEmbedder()).match(
        [skill("React", "react")], [skill("Acme UI Kit")]
    )

    assert result.status == "matched"


async def test_an_unknown_requirement_can_match_a_known_cv_skill() -> None:
    [result] = await matcher(ToyMultilingualEmbedder()).match(
        [skill("Acme UI Kit")], [skill("React", "react")]
    )

    assert result.status == "matched" and result.method == "semantic"


async def test_a_custom_dictionary_decides_what_counts_as_known() -> None:
    dictionary = SkillDictionary.from_json(
        '{"version": 1, "skills": [{"canonical": "alpha topic", "scope": "general"},'
        ' {"canonical": "beta topic", "scope": "general"}]}'
    )
    provider = FakeEmbeddingProvider({"alpha topic": [1.0, 0.0], "beta topic": [0.99, 0.141]})

    [result] = await matcher(provider, dictionary=dictionary).match(
        [skill("alpha topic")], [skill("beta topic")]
    )

    assert result.status == "missing"


# === the threshold ====================================================================

PAIR = {"alpha topic": [1.0, 0.0], "beta topic": [0.6, 0.8]}  # cosine exactly 0.6


async def test_a_requirement_is_matched_when_the_similarity_reaches_the_threshold() -> None:
    reached = await matcher(FakeEmbeddingProvider(PAIR), threshold=0.6).match(
        [skill("alpha topic")], [skill("beta topic")]
    )
    above = await matcher(FakeEmbeddingProvider(PAIR), threshold=0.61).match(
        [skill("alpha topic")], [skill("beta topic")]
    )

    assert reached[0].status == "matched" and reached[0].similarity == 0.6
    assert above[0].status == "missing" and above[0].similarity == 0.6


async def test_a_missing_requirement_still_reports_its_closest_counterpart() -> None:
    [result] = await matcher(FakeEmbeddingProvider(PAIR), threshold=0.9).match(
        [skill("alpha topic")], [skill("beta topic")]
    )

    assert result.status == "missing" and result.method == "semantic"
    assert result.candidate is not None and result.candidate.original == "beta topic"


async def test_the_threshold_can_be_chosen_for_one_call() -> None:
    instance = matcher(FakeEmbeddingProvider(PAIR), threshold=0.9)

    [strict] = await instance.match([skill("alpha topic")], [skill("beta topic")])
    [lenient] = await instance.match([skill("alpha topic")], [skill("beta topic")], threshold=0.5)

    assert (strict.status, lenient.status) == ("missing", "matched")


@pytest.mark.parametrize("bad", [-0.01, 1.01, 2.0, -1.0])
async def test_a_threshold_outside_zero_to_one_is_rejected(bad: float) -> None:
    with pytest.raises(ValueError, match="between 0.0 and 1.0"):
        matcher(FakeEmbeddingProvider(), threshold=bad)
    with pytest.raises(ValueError, match="between 0.0 and 1.0"):
        await matcher(FakeEmbeddingProvider()).match([skill("x")], [skill("y")], threshold=bad)


@pytest.mark.parametrize("edge", [0.0, 1.0])
async def test_the_threshold_may_be_zero_or_one(edge: float) -> None:
    [result] = await matcher(FakeEmbeddingProvider(PAIR), threshold=edge).match(
        [skill("alpha topic")], [skill("beta topic")]
    )

    assert result.status == ("matched" if edge == 0.0 else "missing")


# === mapping every requirement to its best counterpart ================================


async def test_each_requirement_takes_its_highest_scoring_candidate() -> None:
    provider = FakeEmbeddingProvider(
        {
            "need one": [1.0, 0.0, 0.0],
            "need two": [0.0, 1.0, 0.0],
            "far": [0.0, 0.0, 1.0],
            "near one": [0.9, 0.436, 0.0],
            "near two": [0.436, 0.9, 0.0],
            "nearest one": [0.99, 0.141, 0.0],
        }
    )

    results = await matcher(provider, threshold=0.8).match(
        [skill("need one"), skill("need two")],
        [skill("far"), skill("near one"), skill("near two"), skill("nearest one")],
    )

    assert [r.candidate.original for r in results if r.candidate] == ["nearest one", "near two"]
    assert [r.status for r in results] == ["matched", "matched"]


async def test_on_a_tie_the_first_candidate_wins() -> None:
    provider = FakeEmbeddingProvider(
        {"need": [1.0, 0.0], "first": [0.8, 0.6], "second": [0.8, 0.6]}
    )

    [result] = await matcher(provider, threshold=0.5).match(
        [skill("need")], [skill("first"), skill("second")]
    )

    assert result.candidate is not None and result.candidate.original == "first"


async def test_the_result_has_one_entry_per_requirement_in_the_given_order() -> None:
    requirements = [
        skill("K8s", "kubernetes"),  # exact
        skill("Data Preprocessing"),  # semantic, matched
        skill("Quantum Gardening"),  # semantic, missing
        skill("Docker", "docker"),  # exact
    ]
    candidates = [
        skill("Kubernetes", "kubernetes"),
        skill("Docker", "docker"),
        skill("Veri Ön İşleme"),
    ]

    results = await matcher(ToyMultilingualEmbedder()).match(requirements, candidates)

    assert [r.requirement for r in results] == requirements
    assert [r.method for r in results] == ["exact", "semantic", "semantic", "exact"]
    assert [r.status for r in results] == ["matched", "matched", "missing", "matched"]


async def test_the_same_requirement_twice_is_matched_twice() -> None:
    results = await matcher(ToyMultilingualEmbedder()).match(
        [skill("Data Preprocessing"), skill("Data Preprocessing")], [skill("Veri Ön İşleme")]
    )

    assert [r.status for r in results] == ["matched", "matched"]


# === edge cases =======================================================================


async def test_without_requirements_the_result_is_empty_and_nothing_is_asked() -> None:
    provider = FakeEmbeddingProvider()

    assert await matcher(provider).match([], [skill("Python", "python")]) == []
    assert provider.calls == []


async def test_a_cv_without_items_misses_every_requirement_without_any_call() -> None:
    provider = FakeEmbeddingProvider()

    results = await matcher(provider).match([skill("Python", "python"), skill("SQL", "sql")], [])

    assert [(r.status, r.method, r.similarity, r.candidate) for r in results] == [
        ("missing", "none", 0.0, None)
    ] * 2
    assert provider.calls == []


# === performance: one batch, cached, vectorized =======================================


async def test_everything_goes_to_the_provider_in_one_call() -> None:
    provider = ToyMultilingualEmbedder()
    requirements = [
        skill("Data Preprocessing"),
        skill("Quantum Gardening"),
        skill("Python", "python"),
    ]
    candidates = [skill("Veri Ön İşleme"), skill("Acme Tool"), skill("Java", "java")]

    await matcher(provider).match(requirements, candidates)

    assert len(provider.calls) == 1
    assert len(provider.calls[0]) == 6


async def test_exact_matches_are_not_sent_to_the_provider() -> None:
    provider = ToyMultilingualEmbedder()

    await matcher(provider).match(
        [skill("Python", "python"), skill("Data Preprocessing")],
        [skill("Python", "python"), skill("Veri Ön İşleme")],
    )

    assert provider.calls[0][:1] == ["data preprocessing"]  # only the open requirement comes first
    assert "python" not in provider.calls[0][:1]


async def test_a_second_match_of_the_same_skills_costs_no_provider_call() -> None:
    provider = ToyMultilingualEmbedder()
    instance = matcher(provider)
    requirements, candidates = [skill("Data Preprocessing")], [skill("Veri Ön İşleme")]

    first = await instance.match(requirements, candidates)
    second = await instance.match(requirements, candidates)

    assert len(provider.calls) == 1
    assert [r.similarity for r in first] == [r.similarity for r in second]


async def test_hundreds_of_requirements_against_thousands_of_items_is_fast() -> None:
    requirements = [skill(f"requirement number {number}") for number in range(150)]
    candidates = [skill(f"cv item number {number}") for number in range(1500)]
    instance = matcher(ToyMultilingualEmbedder())

    started = time.perf_counter()
    results = await instance.match(requirements, candidates)
    seconds = time.perf_counter() - started

    assert len(results) == 150 and all(r.status == "missing" for r in results)
    assert seconds < 10.0  # 225,000 pairs, one matrix product


def test_the_matcher_builds_its_decisions_with_numpy_not_with_nested_loops() -> None:
    tree = ast.parse((ROOT / "app" / "services" / "embeddings" / "matcher.py").read_text("utf-8"))
    nested = [
        node
        for outer in ast.walk(tree)
        if isinstance(outer, ast.For | ast.While)
        for node in ast.walk(outer)
        if node is not outer and isinstance(node, ast.For | ast.While)
    ]

    assert nested == []


# === structure ========================================================================


async def test_the_matcher_satisfies_the_interface() -> None:
    assert isinstance(matcher(FakeEmbeddingProvider()), RequirementMatcher)


def test_the_domain_contract_has_no_numpy_and_no_sdk() -> None:
    for folder in ("embeddings", "matching"):
        for path in (ROOT / "app" / "core" / folder).rglob("*.py"):
            tree = ast.parse(path.read_text("utf-8"))
            imported = {
                alias.name.split(".")[0]
                for node in ast.walk(tree)
                if isinstance(node, ast.Import)
                for alias in node.names
            } | {
                node.module.split(".")[0]
                for node in ast.walk(tree)
                if isinstance(node, ast.ImportFrom) and node.module and node.level == 0
            }
            assert not imported & {"numpy", "openai", "httpx", "tenacity"}, path


@pytest.mark.parametrize(
    ("wanted", "has", "alike"),
    [("tableau", "power bi", True), ("aws", "azure", True), ("tableau", "sql", False)],
)
async def test_a_tool_of_the_same_kind_is_a_near_miss_and_never_a_match(
    wanted: str, has: str, alike: bool
) -> None:
    for threshold in (0.85, 0.7):
        [result] = await matcher(ToyMultilingualEmbedder(), threshold=threshold).match(
            [skill(wanted, wanted)], [skill("python", "python"), skill(has, has)]
        )
        assert result.status == "missing"
        assert (result.similarity > 0.65) is alike
        if alike:
            assert result.candidate == skill(has, has)
