"""Analyze: read the job (S2-2), normalize the skills (S2-3), match (S2-4), score and decide (S2-5).

This only puts the services of Sprint 2 in order. The one thing it does for speed: the posting is
read by the model while the skills of the CV are normalized, because neither needs the other.

Scoring one CV against many postings (the job search): normalize the CV **once** with
:meth:`MatchAnalyzer.normalize_cv` and give the result to :meth:`MatchAnalyzer.analyze_normalized`
for each posting. Normalizing it again per posting cost a model call each time, and the answers
could differ a little, so the same CV was scored with slightly different skills.
Nothing is stored or logged: the CV and the posting live in the call.
"""

from datetime import date

from app.core.decision import DecisionMaker
from app.core.job_posting import JobPostingParser
from app.core.phrasing import Language
from app.core.scoring import ScoringEngine
from app.core.skills import SkillNormalizer
from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.match import AnalyzeResponse
from app.schemas.normalized import NormalizedCV
from app.services.match.concurrent import gather_pair
from app.services.match.gate import optimization_allowed
from app.services.scoring.service import ScoredMatches, ScoringService
from app.services.skills import normalize_cv, normalize_job_posting


class MatchAnalyzer:
    """CV and posting text in; job, score with gaps and traffic light out."""

    def __init__(
        self,
        job_parser: JobPostingParser,
        normalizer: SkillNormalizer,
        scoring: ScoringEngine,
        decision: DecisionMaker,
    ) -> None:
        self._job_parser = job_parser
        self._normalizer = normalizer
        self._scoring = scoring
        self._decision = decision

    async def analyze(
        self, cv: CV, job_text: str, *, language: Language = "tr", as_of: date | None = None
    ) -> AnalyzeResponse:
        """See :class:`app.core.match.MatchAnalysis`."""
        job, normalized_cv = await gather_pair(
            self._job_parser.parse(job_text), self.normalize_cv(cv)
        )
        return await self._finish(job, normalized_cv, language=language, as_of=as_of)

    async def normalize_cv(self, cv: CV) -> NormalizedCV:
        """The skills of ``cv`` normalized: once per search, shared by every posting."""
        return await normalize_cv(cv, self._normalizer)

    async def analyze_normalized(
        self,
        normalized_cv: NormalizedCV,
        job_text: str,
        *,
        language: Language = "tr",
        as_of: date | None = None,
    ) -> AnalyzeResponse:
        """Like :meth:`analyze`, with a CV that is already normalized (no model call for it)."""
        job = await self._job_parser.parse(job_text)
        return await self._finish(job, normalized_cv, language=language, as_of=as_of)

    async def _finish(
        self,
        job: JobPosting,
        normalized_cv: NormalizedCV,
        *,
        language: Language,
        as_of: date | None,
    ) -> AnalyzeResponse:
        normalized_job = await normalize_job_posting(job, self._normalizer)
        scoring = await self._scoring.score(
            normalized_job, normalized_cv, language=language, as_of=as_of
        )
        decision = self._decision.decide(scoring, language=language)
        return AnalyzeResponse(
            job=job,
            scoring=scoring,
            decision=decision,
            optimization_allowed=optimization_allowed(decision),
        )

    async def analyze_scored(
        self, cv: CV, job_text: str, *, language: Language = "tr", as_of: date | None = None
    ) -> tuple[JobPosting, ScoredMatches]:
        """Like :meth:`analyze`, but gives the posting as read (not normalized, as ``/optimize``
        takes it) and the matches the score is made of (what analyze-mine labels)."""
        if not isinstance(self._scoring, ScoringService):
            raise TypeError("the scoring engine of this analyzer does not give its matches")
        job, normalized_cv = await gather_pair(
            self._job_parser.parse(job_text), normalize_cv(cv, self._normalizer)
        )
        normalized_job = await normalize_job_posting(job, self._normalizer)
        scored = await self._scoring.score_with_matches(
            normalized_job, normalized_cv, language=language, as_of=as_of
        )
        return job, scored
