"""Optimize: the baseline and its traffic light, then the whole chain of Sprint 3.

The score is **worked out here, never taken from the client**. The same engine, the same
normalizer (with its memory) and the same reference day are used for the label and for the
pipeline, so the number the label was made from is the baseline the pipeline reports. A low score
locks nothing: what the CV does not hold is never written into it, whatever the score.

The chain (tailor, validate and retry or fall back, re-score, cover letter) is the
``OptimizationRunner`` of S3-4; this class does not repeat any of it.
"""

from datetime import date

from app.core.decision import DecisionMaker
from app.core.phrasing import Language
from app.core.scoring import ScoringEngine
from app.core.skills import SkillNormalizer
from app.core.uplift import OptimizationRunner
from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.match import OptimizeResponse
from app.services.match.concurrent import gather_pair
from app.services.skills import normalize_cv, normalize_job_posting


class MatchOptimizer:
    """CV and job in; the optimized CV, its uplift and its cover letter out."""

    def __init__(
        self,
        normalizer: SkillNormalizer,
        scoring: ScoringEngine,
        decision: DecisionMaker,
        pipeline: OptimizationRunner,
    ) -> None:
        self._normalizer = normalizer
        self._scoring = scoring
        self._decision = decision
        self._pipeline = pipeline

    async def optimize(
        self,
        cv: CV,
        job: JobPosting,
        *,
        company_name: str | None = None,
        language: Language = "tr",
        as_of: date | None = None,
    ) -> OptimizeResponse:
        """See :class:`app.core.match.MatchOptimization`."""
        day = as_of or date.today()  # one day for the label and for the pipeline
        normalized_job, normalized_cv = await gather_pair(
            normalize_job_posting(job, self._normalizer), normalize_cv(cv, self._normalizer)
        )
        baseline = await self._scoring.score(
            normalized_job, normalized_cv, language=language, as_of=day
        )
        decision = self._decision.decide(baseline, language=language)
        outcome = await self._pipeline.run(
            cv, job, company_name=company_name, language=language, as_of=day
        )
        return OptimizeResponse(decision=decision, outcome=outcome)
