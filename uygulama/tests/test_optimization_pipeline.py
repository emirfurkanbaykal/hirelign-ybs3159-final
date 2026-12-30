"""Integration tests of the pipeline: score, tailor (mocked LLM), re-score, measure the uplift.

The real stack runs: the real scoring engine (with a toy embedding model), the real
tailoring loop and hallucination validator, and a scripted generator in place of the LLM.
"""

import ast
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.core.config import Settings
from app.core.optimization import FabricatedItem, HallucinationError
from app.core.scoring import NoScorableRequirementsError
from app.core.uplift import OptimizationRunner
from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.normalized import NormalizedCV, NormalizedJobPosting
from app.schemas.optimization import OptimizedCV
from app.schemas.scoring import ScoringResult
from app.services.embeddings import EmbeddingCache, EmbeddingService, SemanticMatcher
from app.services.hallucination import build_hallucination_validator
from app.services.optimization import TailoringService
from app.services.scoring import ScoringConfig, ScoringService
from app.services.skills import HybridSkillNormalizer, SkillDictionary
from app.services.uplift import OptimizationPipeline, build_optimization_pipeline
from tests.embedding_fakes import ToyMultilingualEmbedder
from tests.fakes import FakeLLMProvider
from tests.golden_set.loader import bundled_golden_set
from tests.golden_set.scoring_adapter import GOLDEN_AS_OF, LabelsJobParser
from tests.optimization_samples import answer_dict, every_sentence_with, rewrite_all, sample_cv
from tests.uplift_samples import uplift_job

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).resolve().parent.parent
DICTIONARY = SkillDictionary.bundled()
NORMALIZER = HybridSkillNormalizer(DICTIONARY)
VALIDATOR = build_hallucination_validator()
CV_ = sample_cv()
JOB = uplift_job()
DAY = date(2026, 10, 1)


class Generator:
    """Answers with scripted answers and remembers the gap analysis it was given."""

    def __init__(self, *answers: OptimizedCV, repeat: bool = False) -> None:
        self._answers = list(answers)
        self._repeat = repeat
        self.scorings: list[ScoringResult] = []

    async def generate(
        self, cv: CV, job: JobPosting, scoring: ScoringResult, *, feedback: Any = ()
    ) -> OptimizedCV:
        self.scorings.append(scoring)
        return self._answers[0] if self._repeat else self._answers.pop(0)


class Faithful:
    """A generator that rewrites nothing new (the safest answer there is)."""

    async def generate(self, cv: CV, job: Any, scoring: Any, *, feedback: Any = ()) -> OptimizedCV:
        return rewrite_all(cv)


class CountingEngine:
    """Wraps the scoring engine and counts its calls."""

    def __init__(self, inner: ScoringService) -> None:
        self._inner = inner
        self.calls = 0

    async def score(
        self, job: NormalizedJobPosting, cv: NormalizedCV, **kwargs: Any
    ) -> ScoringResult:
        self.calls += 1
        return await self._inner.score(job, cv, **kwargs)


def scorer(config: ScoringConfig | None = None) -> ScoringService:
    matcher = SemanticMatcher(
        EmbeddingService(ToyMultilingualEmbedder(), EmbeddingCache(999)), threshold=0.85
    )
    return ScoringService(matcher, config=config or ScoringConfig())


def pipeline(
    generator: Any,
    *,
    surface: bool = True,
    scoring: Any = None,
    validator: Any = VALIDATOR,
    retries: int = 1,
    today: Callable[[], date] = lambda: DAY,
) -> OptimizationPipeline:
    tailor = TailoringService(generator, VALIDATOR, max_retries=retries)
    return OptimizationPipeline(
        scoring or scorer(), tailor, NORMALIZER, validator, surface_skills=surface, today=today
    )


# === the re-scoring follows a successful loop =========================================


async def test_a_successful_optimization_is_re_scored_and_the_uplift_is_returned() -> None:
    outcome = await pipeline(Faithful()).run(CV_, JOB, language="en")

    assert outcome.tailoring.status == "optimized" and outcome.uplift is not None
    uplift = outcome.uplift
    assert (uplift.original_score, uplift.optimized_score, uplift.delta) == (70, 100, 30)
    assert uplift.surfaced_skills == ["pytest"] and uplift.message.startswith(
        "Your match score went from 70% to 100%"
    )
    assert outcome.baseline.score == uplift.original_score == 70


class LosesANumber:
    """A generator whose rewrite is clean but drops the 20 of the first bullet."""

    async def generate(self, cv: CV, job: Any, scoring: Any, *, feedback: Any = ()) -> OptimizedCV:
        answer = rewrite_all(cv)
        answer.work_experience[0].bullet_points[0].text = "Built REST APIs in Python with FastAPI."
        answer.work_experience[1].bullet_points[0].text = "Maintained the internal REST APIs."
        return answer


async def test_the_pipeline_reports_the_items_that_fell_back_and_the_uplift_is_unchanged() -> None:
    clean = await pipeline(Faithful()).run(CV_, JOB, language="en")
    outcome = await pipeline(LosesANumber()).run(CV_, JOB, language="en")

    assert outcome.tailoring.status == "optimized" and outcome.tailoring.fallback_items == 1
    assert outcome.cv.work_experience[0].bullet_points == CV_.work_experience[0].bullet_points
    assert outcome.cv.work_experience[1].bullet_points[0] == "Maintained the internal REST APIs."
    assert clean.tailoring.fallback_items == 0
    assert outcome.uplift is not None and clean.uplift is not None
    assert outcome.uplift.delta == clean.uplift.delta  # the uplift calculation is the same


async def test_the_cv_to_use_is_the_tailored_cv_with_the_surfaced_skill() -> None:
    outcome = await pipeline(Faithful()).run(CV_, JOB)

    assert outcome.cv.skills.technical_skills == [*CV_.skills.technical_skills, "pytest"]
    assert outcome.cv.work_experience[0].company == CV_.work_experience[0].company
    assert CV_.skills.technical_skills == [
        "Python",
        "FastAPI",
        "PostgreSQL",
        "Docker",
    ]  # the original is not touched


async def test_without_surfacing_a_rewrite_of_the_sentences_alone_gains_nothing() -> None:
    outcome = await pipeline(Faithful(), surface=False).run(CV_, JOB)

    assert outcome.uplift is not None
    assert (outcome.uplift.delta, outcome.uplift.surfaced_skills) == (0, [])
    assert outcome.cv.skills == CV_.skills


async def test_the_baseline_is_the_gap_analysis_the_tailoring_used() -> None:
    generator = Generator(rewrite_all(CV_))

    outcome = await pipeline(generator).run(CV_, JOB)

    assert generator.scorings == [outcome.baseline]
    assert outcome.baseline.missing_critical_skills == ["pytest"]


async def test_the_original_cv_is_never_changed() -> None:
    before = CV_.model_dump()

    await pipeline(Faithful()).run(CV_, JOB)

    assert CV_.model_dump() == before


# === a fallback or an unchanged CV is not scored again ================================


async def test_after_a_fallback_the_original_cv_comes_back_without_an_uplift() -> None:
    poisoned = every_sentence_with(CV_, "using Zorbify and Kafka.")
    counting = CountingEngine(scorer())

    outcome = await pipeline(Generator(poisoned, repeat=True), scoring=counting).run(
        CV_, JOB, language="en"
    )

    assert outcome.tailoring.status == "fallback" and outcome.uplift is None
    assert outcome.cv == CV_ and outcome.cv is not CV_
    assert (
        outcome.tailoring.warning is not None and counting.calls == 1
    )  # only the baseline was scored


async def test_a_cv_with_nothing_to_rewrite_has_no_uplift() -> None:
    cv = sample_cv(
        summary=None,
        work_experience=[{"company": "Globex Ltd", "job_title": "Developer"}],
        projects=[{"name": "Notes"}],
    )

    outcome = await pipeline(Generator()).run(cv, JOB)

    assert outcome.tailoring.status == "unchanged" and outcome.uplift is None and outcome.cv == cv


# === the same engine, the same weights, the same date =================================


async def test_the_engine_is_used_for_the_baseline_and_twice_for_the_uplift() -> None:
    counting = CountingEngine(scorer())

    await pipeline(Faithful(), scoring=counting).run(CV_, JOB)

    assert counting.calls == 3  # baseline, original again for the uplift, tailored CV


async def test_a_different_weight_changes_the_baseline_and_the_new_score_alike() -> None:
    harsh = scorer(ScoringConfig(critical_penalty=0.0))

    outcome = await pipeline(Faithful(), scoring=harsh).run(CV_, JOB)

    assert outcome.uplift is not None
    assert (outcome.baseline.score, outcome.uplift.original_score) == (79, 79)
    assert (outcome.uplift.optimized_score, outcome.uplift.delta) == (100, 21)


async def test_the_reference_date_is_read_once_for_all_scores() -> None:
    reads: list[int] = []

    def moving_clock() -> date:
        reads.append(1)
        return date(2026, 10, len(reads))  # a different day on every read

    outcome = await pipeline(Faithful(), today=moving_clock).run(CV_, JOB)

    assert len(reads) == 1  # the pipeline reads the clock once; the services get the date
    assert outcome.uplift is not None and outcome.uplift.original_score == outcome.baseline.score


async def test_an_explicit_reference_date_is_used_for_everything() -> None:
    job = JOB.model_copy(update={"minimum_years_of_experience": 6})
    cv = sample_cv()
    cv.work_experience[0].start_date = "2025-01"

    soon = await pipeline(Faithful()).run(cv, job, as_of=date(2026, 1, 1))
    later = await pipeline(Faithful()).run(cv, job, as_of=date(2028, 1, 1))

    assert soon.uplift is not None and later.uplift is not None
    assert soon.baseline.score < later.baseline.score
    assert (
        soon.uplift.original_score == soon.baseline.score
        and later.uplift.original_score == later.baseline.score
    )


# === keyword stuffing =================================================================


def stuffed_answer() -> OptimizedCV:
    data = answer_dict(rewrite_all(CV_))
    data["work_experience"][0]["bullet_points"][0]["text"] = (
        "Built REST APIs in " + ", ".join(["Python"] * 15) + " for 20 internal teams."
    )
    return OptimizedCV.model_validate(data)


async def test_a_stuffed_answer_is_rewritten_by_the_loop_so_the_score_is_not_penalized() -> None:
    outcome = await pipeline(Generator(stuffed_answer(), repeat=True)).run(CV_, JOB, language="en")

    # S8-3b: the rule check refuses the repetition, so the position goes back to the original
    # text and the uplift has nothing to penalize (the score never loses points afterwards).
    assert outcome.tailoring.fallback_where == ("work_experience[0]",)
    assert outcome.uplift is not None and not outcome.uplift.stuffing.detected
    assert outcome.uplift.stuffing.penalty == 0
    assert "Python, Python" not in outcome.cv.model_dump_json()


def test_the_uplift_still_penalizes_a_cv_that_got_past_the_loop() -> None:
    from app.services.uplift.stuffing import detect_keyword_stuffing

    stuffed = CV_.model_copy(deep=True)
    stuffed.work_experience[0].bullet_points[0] = "Built APIs in " + ", ".join(["Python"] * 6)

    report = detect_keyword_stuffing(CV_, stuffed, ["Python"], SkillDictionary.bundled())

    assert report.detected and report.penalty == 5


async def test_the_penalty_does_not_apply_to_an_honest_rewrite() -> None:
    outcome = await pipeline(Faithful()).run(CV_, JOB)

    assert outcome.uplift is not None and outcome.uplift.stuffing.penalty == 0


# === the hallucination barrier covers the surfaced skills too =========================


class RefusingGuard:
    """A validator that accepts the tailoring but refuses the CV with surfaced skills."""

    def __init__(self) -> None:
        self.calls = 0

    async def validate_optimized(self, original: CV, optimized: OptimizedCV) -> None:
        return None

    async def validate(self, original: CV, optimized: CV) -> None:
        self.calls += 1
        if optimized.skills != original.skills:
            raise HallucinationError([FabricatedItem("skill", "pytest", "skills.technical_skills")])


async def test_surfaced_skills_that_the_validator_refuses_are_not_used() -> None:
    guard = RefusingGuard()
    tailor = TailoringService(Faithful(), guard, max_retries=1)
    runner = OptimizationPipeline(scorer(), tailor, NORMALIZER, guard, today=lambda: DAY)

    outcome = await runner.run(CV_, JOB)

    assert outcome.uplift is not None and outcome.uplift.surfaced_skills == []
    assert outcome.cv.skills == CV_.skills and outcome.uplift.delta == 0 and guard.calls >= 2


# === errors that must not be hidden ===================================================


async def test_a_posting_without_scorable_skills_is_refused_before_any_tailoring() -> None:
    generator = Generator()

    with pytest.raises(NoScorableRequirementsError):
        await pipeline(generator).run(CV_, JobPosting(soft_skills=["Teamwork"]))

    assert generator.scorings == []


# === the 15 golden CVs ================================================================


async def test_every_golden_cv_is_tailored_and_measured_without_false_alarms() -> None:
    golden = bundled_golden_set()
    parser = LabelsJobParser(golden)
    runner = pipeline(Faithful())

    for case in golden.cases:
        job = await parser.parse(case.job.description)

        outcome = await runner.run(case.cv, job, as_of=GOLDEN_AS_OF)

        assert outcome.tailoring.status == "optimized" and outcome.uplift is not None, case.id
        assert outcome.uplift.original_score == outcome.baseline.score, case.id
        assert outcome.uplift.stuffing.detected is False, case.id  # no stuffing in honest CVs
        assert outcome.uplift.delta == 0, case.id  # nothing new is claimed, so nothing is gained


async def test_a_model_that_always_hallucinates_leaves_every_golden_cv_as_it_was() -> None:
    golden = bundled_golden_set()
    parser = LabelsJobParser(golden)

    for case in golden.cases:
        job = await parser.parse(case.job.description)
        poison = Generator(every_sentence_with(case.cv, "using Zorbify."), repeat=True)

        outcome = await pipeline(poison).run(case.cv, job, as_of=GOLDEN_AS_OF)

        assert outcome.tailoring.status == "fallback" and outcome.uplift is None, case.id
        assert outcome.cv == case.cv, case.id


# === factory, settings, structure =====================================================


async def test_the_pipeline_is_built_from_the_settings(settings: Settings) -> None:
    llm = FakeLLMProvider(answer_dict(rewrite_all(CV_)))

    runner = build_optimization_pipeline(
        settings, llm, embedding_provider=ToyMultilingualEmbedder(), cover_letters=False
    )
    outcome = await runner.run(CV_, JOB, as_of=DAY)

    assert isinstance(runner, OptimizationRunner)
    assert outcome.uplift is not None and outcome.uplift.delta == 25


async def test_the_settings_switch_surfacing_off_and_set_the_stuffing_limits(
    settings: Settings,
) -> None:
    off = settings.model_copy(update={"surface_evidenced_skills": False})
    llm = FakeLLMProvider(answer_dict(rewrite_all(CV_)))

    outcome = await build_optimization_pipeline(
        off, llm, embedding_provider=ToyMultilingualEmbedder(), cover_letters=False
    ).run(CV_, JOB, as_of=DAY)
    assert outcome.uplift is not None and outcome.uplift.delta == 0


async def test_the_settings_set_the_stuffing_limits_and_the_penalty(settings: Settings) -> None:
    data = answer_dict(rewrite_all(CV_))
    data["work_experience"][0]["bullet_points"][0][
        "text"
    ] = "Python APIs: Python, Python for 20 teams."

    async def outcome_for(updates: dict[str, Any]) -> Any:
        llm = FakeLLMProvider(data, data, data)
        runner = build_optimization_pipeline(
            settings.model_copy(update=updates),
            llm,
            embedding_provider=ToyMultilingualEmbedder(),
            cover_letters=False,
        )
        return await runner.run(CV_, JOB, as_of=DAY)

    default = await outcome_for({})  # three mentions in one position, two allowed: rewritten
    assert default.tailoring.fallback_where == ("work_experience[0]",)
    relaxed = await outcome_for({"stuffing_max_mentions_per_position": 3})
    assert relaxed.tailoring.fallback_where == () and relaxed.uplift.stuffing.penalty == 0


def imports_of(folder: str) -> set[str]:
    found: set[str] = set()
    for path in (ROOT / folder).rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.Import):
                found.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                found.add(node.module)
    return found


def test_the_uplift_code_has_no_scoring_logic_of_its_own() -> None:
    names = imports_of("app/services/uplift")

    assert not [n for n in names if n.startswith("app.services.scoring.formula")]
    assert not [n for n in names if n == "app.services.scoring.experience"]
    for path in (ROOT / "app" / "services" / "uplift").glob("*.py"):
        constants = {
            n.value
            for n in ast.walk(ast.parse(path.read_text("utf-8")))
            if isinstance(n, ast.Constant)
        }
        assert not constants & {0.8, 0.2, 0.45}, path.name  # no weights of a formula in here


def test_the_uplift_code_uses_no_provider_sdk() -> None:
    names = {
        n.split(".")[0] for n in imports_of("app/services/uplift") | imports_of("app/core/uplift")
    }

    assert not names & {
        "openai",
        "httpx",
        "httpx2",
        "fastapi",
        "starlette",
        "streamlit",
        "numpy",
        "tenacity",
    }
