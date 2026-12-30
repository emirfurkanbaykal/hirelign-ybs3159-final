"""The scoring formula against the golden set (S2-1): the evaluation the card asks for.

``offline_matcher`` runs the whole chain (normalization, semantic matching, scoring) on the 15
golden CV and posting pairs with perfect parsing and a toy embedding model, so the result is the
same every time and needs no network. The same engine runs from the golden set command line:

    python -m tests.golden_set --matcher tests.golden_set.scoring_adapter:offline_matcher
"""

import pytest

from app.core.llm import LLMConfigurationError
from app.services.embeddings import EmbeddingCache, EmbeddingService, SemanticMatcher
from app.services.scoring import ScoringConfig, ScoringService
from app.services.skills import HybridSkillNormalizer, SkillDictionary
from tests.embedding_fakes import ToyMultilingualEmbedder
from tests.golden_set import __main__ as cli
from tests.golden_set.evaluation import evaluate_golden_set, render_report
from tests.golden_set.loader import bundled_golden_set
from tests.golden_set.schema import GoldenCase
from tests.golden_set.scoring_adapter import (
    LabelsJobParser,
    ScoringGoldenMatcher,
    live_matcher,
    offline_matcher,
)

pytestmark = pytest.mark.anyio

GOLDEN = bundled_golden_set()
CASE_IDS = [case.id for case in GOLDEN.cases]


def matcher_with(config: ScoringConfig) -> ScoringGoldenMatcher:
    """The offline engine with another formula, to see whether the golden set notices."""
    semantic = SemanticMatcher(
        EmbeddingService(ToyMultilingualEmbedder(), EmbeddingCache(5000)), threshold=0.85
    )
    return ScoringGoldenMatcher(
        LabelsJobParser(GOLDEN),
        HybridSkillNormalizer(SkillDictionary.bundled()),
        ScoringService(semantic, config=config),
    )


async def failed_cases(config: ScoringConfig) -> set[str]:
    report = await evaluate_golden_set(GOLDEN, matcher_with(config))
    return {result.case_id for result in report.results if not result.passed}


# === the formula passes the golden set ================================================


async def test_the_formula_passes_every_golden_case() -> None:
    report = await evaluate_golden_set(GOLDEN, offline_matcher())

    assert report.total == 15 and report.failed == 0, "\n".join(render_report(report))
    assert report.score_in_range_rate == report.status_accuracy == 1.0
    assert report.missing_skill_precision == report.missing_skill_recall == 1.0


@pytest.mark.parametrize("case_id", CASE_IDS)
async def test_each_golden_case_gets_its_score_status_and_missing_skills(case_id: str) -> None:
    report = await evaluate_golden_set(GOLDEN, offline_matcher(), only=[case_id])

    [result] = report.results
    assert result.passed, result.problems


async def test_the_scores_follow_the_scenarios() -> None:
    report = await evaluate_golden_set(GOLDEN, offline_matcher())
    scores = {result.case_id: result.observed.score for result in report.results if result.observed}

    assert scores["perfect-backend-python-en"] == scores["perfect-digital-marketing-tr"] == 100
    assert (
        scores["mismatch-chef-vs-data-scientist"] == scores["mismatch-accountant-vs-devops-en"] == 0
    )
    assert all(
        65 <= scores[case_id] <= 79 for case_id in CASE_IDS if case_id.startswith("partial-")
    )
    assert scores["experience-gap-junior-vs-senior-en"] < 65  # skills match, experience does not
    assert scores["cross-language-ml-engineer-tr-en"] >= 80  # TR skills meet EN requirements


async def test_no_golden_case_without_a_matching_skill_scores_above_the_cap() -> None:
    report = await evaluate_golden_set(GOLDEN, offline_matcher())

    for result in report.results:
        case = GOLDEN.case(result.case_id)
        everything_missing = len(case.expected_missing_critical_skills) == len(
            case.job.annotations.required_skills
        )
        if everything_missing and result.observed:
            assert result.observed.score <= 20


# === the golden set notices when the formula changes ==================================


async def test_without_the_critical_penalty_the_partial_matches_fail() -> None:
    failed = await failed_cases(ScoringConfig(critical_penalty=0.0))

    assert {"partial-backend-missing-kubernetes-en", "partial-hr-missing-labor-law-tr"} <= failed


async def test_without_the_experience_multiplier_the_experience_gap_fails() -> None:
    assert "experience-gap-junior-vs-senior-en" in await failed_cases(
        ScoringConfig(experience_floor=1.0)
    )


async def test_with_a_weaker_mandatory_weight_the_strong_cases_fail() -> None:
    failed = await failed_cases(ScoringConfig(mandatory_weight=0.55, preferred_weight=0.45))

    assert "title-differs-analyst-vs-bi-specialist-tr" in failed  # a perfect candidate drops to 55


async def test_the_default_formula_is_not_one_of_the_variants() -> None:
    assert await failed_cases(ScoringConfig()) == set()


# === the command line and the live engine =============================================


def test_the_golden_set_command_line_evaluates_the_formula(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = cli.main(["--matcher", "tests.golden_set.scoring_adapter:offline_matcher"])

    output = capsys.readouterr().out
    assert code == 0
    assert "Cases: 15 · passed: 15 · failed: 0 · pass rate: 100%" in output
    assert "Problems:" not in output


def test_one_case_can_be_evaluated_from_the_command_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = cli.main(
        [
            "--matcher",
            "tests.golden_set.scoring_adapter:offline_matcher",
            "--case",
            "partial-backend-missing-kubernetes-en",
        ]
    )

    assert code == 0 and "Cases: 1 · passed: 1" in capsys.readouterr().out


@pytest.mark.usefixtures("no_local_env")
def test_the_live_engine_needs_an_api_key(settings: object) -> None:
    with pytest.raises(LLMConfigurationError, match="OPENAI_API_KEY"):
        live_matcher()


async def test_the_stand_in_parser_writes_skills_the_way_the_posting_does() -> None:
    case: GoldenCase = GOLDEN.case("cross-language-ml-engineer-tr-en")

    posting = await LabelsJobParser(GOLDEN).parse(case.job.description)

    assert posting.mandatory_skills == ["Python", "Machine Learning", "Deep Learning", "SQL"]
    assert posting.preferred_skills == ["PyTorch", "MLOps"]
    assert posting.minimum_years_of_experience == 3 and posting.job_title == case.job.title
