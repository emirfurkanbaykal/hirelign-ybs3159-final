"""Tests for the messages of the traffic-light tiers and for the whole chain on the golden set."""

import pytest

from app.core.config import Settings
from app.core.scoring import ScoringEngine
from app.schemas.decision import MatchStatus
from app.schemas.scoring import ScoringResult
from app.services.decision import DecisionEngine
from app.services.embeddings import EmbeddingCache, EmbeddingService, SemanticMatcher
from app.services.scoring import ScoringConfig, ScoringService, build_scoring_service
from app.services.skills import (
    HybridSkillNormalizer,
    SkillDictionary,
    normalize_cv,
    normalize_job_posting,
)
from tests.embedding_fakes import ToyMultilingualEmbedder
from tests.golden_set.loader import bundled_golden_set
from tests.golden_set.scoring_adapter import GOLDEN_AS_OF, LabelsJobParser
from tests.test_decision_engine import ENGINE, scoring_result

pytestmark = pytest.mark.anyio


def message(score: int, *args: object, language: str = "tr", **kwargs: object) -> str:
    result = scoring_result(score, *args, **kwargs)  # type: ignore[arg-type]
    return ENGINE.decide(result, language=language).user_message  # type: ignore[arg-type]


# === red: the gaps ========================================================================


def test_the_red_message_names_the_gaps_and_leaves_the_decision() -> None:
    text = message(52, ("Kubernetes", "Terraform"))

    assert text.startswith("Uyum skorun %52.")
    assert "şu zorunlu koşullar CV'nde görünmüyor: Kubernetes, Terraform." in text
    assert "Eksik beceriler CV'ne eklenmez" in text and "senin kararın" in text


def test_the_red_message_in_english() -> None:
    text = message(52, ("Kubernetes",), language="en")

    assert text.startswith("Your fit score is 52%.")
    assert "do not appear in your CV: Kubernetes." in text and "is your decision" in text
    assert "Missing skills are never added" in text


def test_a_red_score_caused_by_experience_says_so() -> None:
    text = message(60, required_years=7, found_years=1.92, multiplier=0.6)

    assert "Deneyim süren 1,9 yıl; ilan en az 7 yıl istiyor." in text
    assert "zorunlu koşullar" not in text
    english = message(60, required_years=7, found_years=1.92, multiplier=0.6, language="en")
    assert "Your experience is 1.9 years; the posting asks for at least 7." in english


# === yellow: the exact critical skills ========================================


def test_the_yellow_message_lists_every_missing_critical_skill_exactly() -> None:
    skills = ("Kubernetes", "Terraform", "CI/CD")

    text = message(70, skills)

    assert text.startswith("Uyum skorun %70.") and "senin kararın" in text
    assert "koşullar CV'nde görünmüyor: Kubernetes, Terraform, CI/CD." in text
    english = message(70, skills, language="en")
    assert "do not appear in your CV: Kubernetes, Terraform, CI/CD." in english


def test_only_an_extreme_list_of_missing_skills_is_shortened() -> None:
    names = tuple(f"Skill {n}" for n in range(12))

    assert "Skill 9 ve 2 tane daha." in message(70, names)
    assert "Skill 9 and 2 more." in message(70, names, language="en")
    assert "Skill 10" not in message(70, names)
    assert "Skill 9." in message(70, names[:10])  # ten are still listed in full


def test_without_missing_skills_the_yellow_message_names_the_experience_shortfall() -> None:
    text = message(72, required_years=4, found_years=2.0, multiplier=0.73)

    assert "Deneyim süren 2 yıl; ilan en az 4 yıl istiyor." in text
    assert "koşullar" not in text


def test_without_missing_skills_or_a_shortfall_the_yellow_message_names_improvable_points() -> None:
    assert "Geliştirebileceğin alanlar: Redis, AWS." in message(72, (), ("Redis", "AWS"))
    assert "Areas you can improve: Redis." in message(72, (), ("Redis",), language="en")
    assert message(72) == "Uyum skorun %72. Başvurup başvurmamak senin kararın."


def test_experience_that_could_not_be_checked_is_never_blamed() -> None:
    text = message(60, required_years=5, found_years=None, verified=False, multiplier=1.0)

    assert "Deneyim süren" not in text


def test_enough_experience_is_never_reported_as_a_shortfall() -> None:
    text = message(72, ("Kubernetes",), required_years=3, found_years=5.0, multiplier=1.0)

    assert "Deneyim süren" not in text and "Kubernetes" in text


def test_unchecked_experience_is_not_blamed_even_if_the_result_says_otherwise() -> None:
    text = message(60, required_years=5, found_years=None, verified=False, multiplier=0.5)

    assert "Deneyim süren" not in text


# === green: most criteria appear ================================


def test_the_green_message_says_most_criteria_appear_and_promises_nothing() -> None:
    text = message(91)

    assert text == "Uyum skorun %91. İlandaki koşulların çoğu CV'nde görünüyor."
    english = message(91, language="en")
    assert english == "Your fit score is 91%. Most of the posting's criteria appear in your CV."


def test_the_green_message_may_suggest_preferred_skills_without_claiming_them() -> None:
    text = message(88, (), ("Redis", "AWS"))

    assert "Sende varsa" in text and "Redis, AWS." in text
    assert "if you have them" in message(88, (), ("Redis",), language="en")


def test_a_green_score_with_a_missing_critical_skill_still_says_so() -> None:
    assert "CV'nde görünmeyen zorunlu koşullar: Kubernetes." in message(85, ("Kubernetes",))


# === all tiers ========================================================================

TIERS = [30, 70, 90]


@pytest.mark.parametrize("score", TIERS)
def test_both_languages_are_written_and_never_leak_a_template(score: int) -> None:
    turkish, english = message(score, ("A",), ("B",)), message(score, ("A",), ("B",), language="en")

    assert turkish != english and turkish and english
    for text in (turkish, english):
        assert not {"{", "}", "None", "[", "]"} & set(text.split()) and "{" not in text
        assert len(text) < 700


@pytest.mark.parametrize("score", TIERS)
def test_the_message_only_names_what_the_result_contains(score: int) -> None:
    text = message(score, ("Alpha Skill",), ("Beta Skill",), language="en")

    assert "Alpha Skill" in text or "Beta Skill" in text or score == 30
    for invented in ("Kubernetes", "Python", "Docker"):
        assert invented not in text


BANNED = {
    "tr": ("öner", "başvurabilirsin", "şans", "kilit", "kilid", "harika", "iniz", "ınız", "unuz"),
    "en": ("advise", "recommend", "you can apply", "chance", "unlock", "locked", "great"),
}


@pytest.mark.parametrize("language", ["tr", "en"])
@pytest.mark.parametrize("score", [0, 30, 62, 64, 65, 70, 78, 80, 82, 100])
def test_no_message_steers_promises_or_mentions_a_lock(score: int, language: str) -> None:
    """R8: the message says how things are; whether to apply is the person's decision."""
    variants = [
        message(score, language=language),
        message(score, ("A",), ("B",), language=language),
        message(
            score, required_years=7, found_years=1.9, multiplier=0.6, language=language
        ),
        message(
            score,
            required_years=5,
            found_years=None,
            verified=False,
            multiplier=1.0,
            language=language,
        ),
    ]
    for text in variants:
        for word in BANNED[language]:
            assert word not in text.casefold(), (word, text)


# === the whole chain: golden set -> score -> decision =================================


async def golden_decisions() -> dict[str, tuple[ScoringResult, MatchStatus]]:
    golden = bundled_golden_set()
    normalizer = HybridSkillNormalizer(SkillDictionary.bundled())
    matcher = SemanticMatcher(
        EmbeddingService(ToyMultilingualEmbedder(), EmbeddingCache(5000)), threshold=0.85
    )
    scoring = ScoringService(matcher)
    found: dict[str, tuple[ScoringResult, MatchStatus]] = {}
    for case in golden.cases:
        job = await normalize_job_posting(
            await LabelsJobParser(golden).parse(case.job.description), normalizer
        )
        result = await scoring.score(
            job, await normalize_cv(case.cv, normalizer), language="en", as_of=GOLDEN_AS_OF
        )
        found[case.id] = (result, MatchStatus(case.expected_status.value))
    return found


async def test_the_decision_for_every_golden_case_is_the_labelled_status() -> None:
    for case_id, (result, expected) in (await golden_decisions()).items():
        decision = ENGINE.decide(result, language="en")

        assert decision.status is expected, case_id
        assert decision.score == result.score and decision.optimization_unlocked is (
            expected is MatchStatus.APPROVED
        )


async def test_the_message_of_every_golden_case_names_the_exact_missing_skills() -> None:
    for case_id, (result, expected) in (await golden_decisions()).items():
        text = ENGINE.decide(result, language="en").user_message

        if expected is not MatchStatus.APPROVED:
            for skill in result.missing_critical_skills:
                assert skill in text, case_id
        if expected is MatchStatus.APPROVED and result.improvable_points:
            assert all(skill in text for skill in result.improvable_points), case_id


# === scoring and decision agree on the green threshold ================================


def test_the_scoring_ceiling_follows_the_green_threshold(settings: Settings) -> None:
    assert ScoringConfig().critical_gap_ceiling == ENGINE.approved_threshold - 1

    stricter = settings.model_copy(update={"approved_threshold": 90})
    engine = build_scoring_service(stricter, ToyMultilingualEmbedder())

    assert isinstance(engine, ScoringEngine) and isinstance(engine, ScoringService)
    assert engine._config.critical_gap_ceiling == 89.0
    assert DecisionEngine(approved_threshold=90).classify(89) is MatchStatus.WARNING_ACTIVE
