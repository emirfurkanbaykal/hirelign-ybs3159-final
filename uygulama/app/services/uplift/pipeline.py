"""The optimization pipeline: score, tailor, re-score. The re-scoring follows the loop at once.

1. The original CV is scored (``baseline``): that result is also the gap analysis the tailoring
   loop (S3-3) gives the model, so the two cannot disagree.
2. The tailoring loop runs (generate, validate, retry, or fall back to the original CV).
3. **Only if it succeeded** (``status="optimized"``): the skills the candidate's own text names are
   surfaced into the skills list (if enabled; the hallucination validator checks the result),
   and the tailored CV is re-scored by the same engine with the same reference date. The uplift is
   the difference in points, minus a penalty for keyword stuffing.

4. Still only after a successful optimization, a **cover letter** is written for the final CV (the
   hallucination validator checks it like the CV), using the strongest skills of the re-scored CV.

A fallback or an unchanged CV is not scored again and gets no letter: nothing changed, so there
is nothing to measure (``uplift`` is ``None``). Whether a candidate may be optimized at all
(the traffic light) is the caller's decision, made from the baseline score.

Privacy: no CV content is logged; log lines hold scores and counts.
"""

import logging
from collections.abc import Callable
from datetime import date

from app.core.cover_letter import CoverLetterWriter
from app.core.optimization import CVTailor, HallucinationError, HallucinationGuard
from app.core.phrasing import Language
from app.core.scoring import ScoringEngine
from app.core.skills import SkillNormalizer
from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.uplift import OptimizationOutcome
from app.services.skills import SkillDictionary, normalize_cv, normalize_job_posting
from app.services.uplift.stuffing import DEFAULT_STUFFING, StuffingConfig
from app.services.uplift.surfacing import surface_evidenced_skills
from app.services.uplift.uplift import UpliftService

logger = logging.getLogger(__name__)


class OptimizationPipeline:
    """Scores a CV, tailors it to a job posting, re-scores it and measures the uplift."""

    def __init__(
        self,
        scoring: ScoringEngine,
        tailor: CVTailor,
        normalizer: SkillNormalizer,
        validator: HallucinationGuard,
        *,
        stuffing: StuffingConfig = DEFAULT_STUFFING,
        surface_skills: bool = True,
        cover_letters: CoverLetterWriter | None = None,
        dictionary: SkillDictionary | None = None,
        today: Callable[[], date] = date.today,
    ) -> None:
        """Create the pipeline.

        Args:
            scoring: The scoring engine (S2-5): the only scorer, used for both scores.
            tailor: The tailoring loop (S3-3).
            normalizer: Canonical skill forms for both CVs (S2-3).
            validator: The hallucination validator, run on the CV with surfaced skills.
            stuffing: The limits of the keyword-stuffing check.
            surface_skills: Add the skills the candidate's own text names to the skills list.
            cover_letters: Writes the cover letter after a successful optimization (``None``:
                no letter).
            dictionary: Synonym dictionary (the bundled one by default).
            today: Gives the date "Present" means in a CV (replaced in tests).
        """
        self._scoring = scoring
        self._tailor = tailor
        self._normalizer = normalizer
        self._validator = validator
        self._surface = surface_skills
        self._letters = cover_letters
        self._dictionary = dictionary if dictionary is not None else SkillDictionary.bundled()
        self._today = today
        self._uplift = UpliftService(
            scoring, normalizer, stuffing=stuffing, dictionary=self._dictionary, today=today
        )

    async def run(
        self,
        cv: CV,
        job: JobPosting,
        *,
        company_name: str | None = None,
        language: Language = "tr",
        as_of: date | None = None,
    ) -> OptimizationOutcome:
        """Score, tailor and re-score (see the module docstring)."""
        day = as_of or self._today()  # read once: both scores use the same date
        normalized_job = await normalize_job_posting(job, self._normalizer)
        baseline = await self._scoring.score(
            normalized_job, await normalize_cv(cv, self._normalizer), language=language, as_of=day
        )

        tailoring = await self._tailor.tailor(cv, job, baseline, language=language)
        if tailoring.status != "optimized":
            logger.info(
                "optimization_pipeline status=%s baseline=%d", tailoring.status, baseline.score
            )
            return OptimizationOutcome(cv=tailoring.cv, tailoring=tailoring, baseline=baseline)

        final, surfaced = tailoring.cv, []
        if self._surface:
            candidate, added = surface_evidenced_skills(cv, tailoring.cv, job, self._dictionary)
            if added:
                try:
                    await self._validator.validate(cv, candidate)
                except HallucinationError as error:
                    # Cannot happen for skills the CV names itself; if it does, do not use them.
                    logger.warning("surfaced_skills_rejected items=%d", len(error.fabricated))
                else:
                    final, surfaced = candidate, added

        uplift = await self._uplift.measure(
            normalized_job, cv, final, surfaced=surfaced, language=language, as_of=day
        )
        letter = None
        if self._letters is not None:
            letter = await self._letters.write(
                final,
                job,
                uplift.optimized_scoring,
                original=cv,
                company_name=company_name,
                language=language,
            )
        logger.info(
            "optimization_pipeline status=optimized baseline=%d optimized=%d delta=%d letter=%s",
            baseline.score,
            uplift.optimized_score,
            uplift.delta,
            letter.status if letter else "off",
        )
        return OptimizationOutcome(
            cv=final, tailoring=tailoring, baseline=baseline, uplift=uplift, cover_letter=letter
        )
