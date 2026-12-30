"""Plugs the scoring engine (S2-5) into the golden set evaluation (S2-1).

The evaluation script of the golden set measures any engine with ``async match(cv, job)``. This
adapter turns the whole pipeline into such an engine::

    job text -> job posting parser -> skill normalization -+
                                                           +-> semantic matching -> score
    CV ----------------------------> skill normalization -+

and reports the score, the traffic-light status and the missing critical skills. Two engines:

``offline_matcher``
    No network, no cost, always the same result. The job posting parser is replaced by the
    human labels of the golden set (perfect parsing) and the embeddings by a toy model, so what
    is measured is the **formula**: S2-3 normalization, S2-4 matching and S2-5 scoring.

``live_matcher``
    The real pipeline: the language model parses the posting, the real embedding model matches.
    It needs ``OPENAI_API_KEY`` and measures everything, including the model's mistakes.

Run either with the golden set command line::

    python -m tests.golden_set --matcher tests.golden_set.scoring_adapter:offline_matcher
    python -m tests.golden_set --matcher tests.golden_set.scoring_adapter:live_matcher
"""

from datetime import date

from app.core.job_posting import JobPostingParser
from app.core.scoring import ScoringEngine
from app.core.skills import SkillNormalizer
from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.services.embeddings import EmbeddingCache, EmbeddingService, SemanticMatcher
from app.services.scoring import ScoringService
from app.services.skills import (
    HybridSkillNormalizer,
    SkillDictionary,
    normalize_cv,
    normalize_job_posting,
)
from tests.embedding_fakes import ToyMultilingualEmbedder
from tests.golden_set.checks import mentions
from tests.golden_set.evaluation import GoldenMatcher, ObservedMatch
from tests.golden_set.loader import bundled_golden_set
from tests.golden_set.schema import GoldenSet, JobInput, status_for_score

# "Present" in the golden CVs means October 2026 (see ``checks.REFERENCE_DATE``).
GOLDEN_AS_OF = date(2026, 10, 1)


class LabelsJobParser:
    """Stands in for the job posting parser: answers with the golden labels (perfect parsing).

    Each skill is written the way the posting writes it (the name or an alias), as a real
    parser would copy it.
    """

    def __init__(self, golden: GoldenSet) -> None:
        self._cases = {case.job.description: case for case in golden.cases}

    async def parse(self, text: str) -> JobPosting:
        case = self._cases[text]
        labels = case.job.annotations

        def written(terms: tuple[str, ...]) -> str:
            return next(term for term in terms if mentions(text, [term]))

        return JobPosting(
            job_title=case.job.title,
            mandatory_skills=[written(label.terms) for label in labels.required_skills],
            preferred_skills=[written(label.terms) for label in labels.preferred_skills],
            minimum_years_of_experience=labels.min_years_experience,
        )


class ScoringGoldenMatcher:
    """The golden set's engine contract (:class:`GoldenMatcher`), answered by the real scoring."""

    def __init__(
        self,
        parser: JobPostingParser | LabelsJobParser,
        normalizer: SkillNormalizer,
        scoring: ScoringEngine,
        *,
        as_of: date = GOLDEN_AS_OF,
    ) -> None:
        self._parser = parser
        self._normalizer = normalizer
        self._scoring = scoring
        self._as_of = as_of

    async def match(self, cv: CV, job: JobInput) -> ObservedMatch:
        posting = await self._parser.parse(job.description)
        normalized_job = await normalize_job_posting(posting, self._normalizer)
        normalized_cv = await normalize_cv(cv, self._normalizer)
        result = await self._scoring.score(
            normalized_job, normalized_cv, language="en", as_of=self._as_of
        )
        return ObservedMatch(
            score=result.score,
            status=status_for_score(result.score),
            missing_critical_skills=tuple(result.missing_critical_skills),
        )


def offline_matcher() -> GoldenMatcher:
    """The formula with perfect parsing, a toy embedding model, no network (see the docstring)."""
    matcher = SemanticMatcher(
        EmbeddingService(ToyMultilingualEmbedder(), EmbeddingCache(5000)), threshold=0.85
    )
    return ScoringGoldenMatcher(
        LabelsJobParser(bundled_golden_set()),
        HybridSkillNormalizer(SkillDictionary.bundled()),
        ScoringService(matcher),
    )


def live_matcher() -> GoldenMatcher:
    """The real pipeline: language model parsing and real embeddings (needs OPENAI_API_KEY)."""
    from app.core.config import load_settings
    from app.services.job_posting import build_job_posting_parser
    from app.services.llm import build_llm_provider
    from app.services.scoring import build_scoring_service
    from app.services.skills import build_skill_normalizer

    settings = load_settings()
    llm = build_llm_provider(settings)
    return ScoringGoldenMatcher(
        build_job_posting_parser(settings, llm),
        build_skill_normalizer(settings, llm),
        build_scoring_service(settings),
    )
