"""Near matches (S8-2): the failure set goes through the dictionary, the normalizer and the matcher.

Each case of ``NEAR_MATCHES`` is a CV skill and a requirement. The ones a person reads as the same
must match; the ones that look alike but are not must not. Nothing here is special to one posting:
the same code decides every case. No embedding or model decides a case: the toy embedder knows
none of these phrases, so a match can only come from the dictionary or from the wording rule.
"""

import pytest

from app.schemas.matching import RequirementMatch
from app.services.embeddings import EmbeddingCache, EmbeddingService, SemanticMatcher
from app.services.embeddings.phrases import contained_skill
from app.services.skills import HybridSkillNormalizer, SkillDictionary
from tests.embedding_fakes import ToyMultilingualEmbedder
from tests.match_failures import NEAR_MATCHES, NearMatch

pytestmark = pytest.mark.anyio

DICTIONARY = SkillDictionary.bundled()
NORMALIZER = HybridSkillNormalizer(DICTIONARY)


def matcher() -> SemanticMatcher:
    return SemanticMatcher(
        EmbeddingService(ToyMultilingualEmbedder(), EmbeddingCache(100)), threshold=0.85
    )


async def match_of(cv_skill: str, requirement: str) -> RequirementMatch:
    cv, job = await NORMALIZER.normalize([cv_skill]), await NORMALIZER.normalize([requirement])
    (match,) = await matcher().match(job, cv)
    return match


@pytest.mark.parametrize(
    "case", NEAR_MATCHES, ids=[f"{c.cv_skill} | {c.requirement}" for c in NEAR_MATCHES]
)
async def test_each_case_of_the_failure_set(case: NearMatch) -> None:
    match = await match_of(case.cv_skill, case.requirement)

    assert (match.status == "matched") is case.should_match, case.why


async def test_the_reported_case_matches_by_the_wording_not_by_a_special_case() -> None:
    match = await match_of("CLTV Modelleme", "CLTV modellerinde gelişim")

    assert match.status == "matched" and match.candidate is not None
    assert match.candidate.original == "CLTV Modelleme"


async def test_every_requirement_gets_a_match_even_when_it_is_missing() -> None:
    cv = await NORMALIZER.normalize(["Python", "CLTV Modelleme"])
    job = await NORMALIZER.normalize(
        ["CLTV modellerinde gelişim", "Kubernetes", "Terraform", "Rust"]
    )

    matches = await matcher().match(job, cv)

    assert [m.requirement.original for m in matches] == [s.original for s in job]
    assert [m.status for m in matches] == ["matched", "missing", "missing", "missing"]


async def test_nothing_is_matched_without_a_skill_in_the_cv() -> None:
    job = await NORMALIZER.normalize(["CLTV modellerinde gelişim", "RFM analizi", "Python"])

    matches = await matcher().match(job, [])

    assert {m.status for m in matches} == {"missing"} and {m.method for m in matches} == {"none"}


async def test_a_skill_only_in_the_requirement_text_is_not_evidence() -> None:
    """The CV does not show Spark, so "Python and Spark" is not met by Python alone."""
    cv = await NORMALIZER.normalize(["Python"])
    job = await NORMALIZER.normalize(["Python ve Spark ile büyük veri işleme"])

    (match,) = await matcher().match(job, cv)

    assert match.status == "missing"


@pytest.mark.parametrize(
    ("cv_skill", "requirement"),
    [
        ("Excel'de", "Excel"),
        ("Python'da", "Python"),
        ("Yapay Zeka", "Artificial Intelligence"),
        ("Veri Ön İşleme", "data preprocessing"),
        ("Müşteri Segmentasyonu", "customer segmentation"),
        ("Churn Analizi", "Churn Prediction"),
        ("CLTV", "Customer Lifetime Value"),
        ("CLV", "Müşteri Yaşam Boyu Değeri"),
        ("İş Zekası", "Business Intelligence"),
    ],
)
async def test_turkish_and_english_forms_of_one_skill_meet(cv_skill: str, requirement: str) -> None:
    match = await match_of(cv_skill, requirement)

    assert match.status == "matched"


async def test_two_different_skills_of_the_dictionary_never_meet_by_wording() -> None:
    cv = await NORMALIZER.normalize(["Java"])
    job = await NORMALIZER.normalize(["Java Spring"])

    assert contained_skill(job[0], cv, DICTIONARY) is None


async def test_a_one_letter_skill_never_matches_by_wording() -> None:
    cv = await NORMALIZER.normalize(["R"])
    job = await NORMALIZER.normalize(["R ile istatistik"])

    assert contained_skill(job[0], cv, DICTIONARY) is None


@pytest.mark.parametrize(
    ("left", "right", "same"),
    [
        ("model", "modellerinde", True),  # a Turkish ending
        ("kubernetes", "kubernetesi", True),
        ("java", "javascript", False),  # under five letters a word is only itself
        ("dart", "dartboard", False),
        ("zentora", "zentorafoundation", False),  # an ending is at most eight letters
        ("zentora", "zentoraxyz", True),
    ],
)
def test_a_word_may_gain_a_short_ending_only(left: str, right: str, same: bool) -> None:
    from app.services.embeddings.phrases import _same_word

    assert _same_word(left, right) is same
