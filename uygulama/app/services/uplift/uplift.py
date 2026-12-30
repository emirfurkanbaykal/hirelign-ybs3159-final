"""Re-scoring and the uplift: what the tailored CV gained, in points.

Both scores come from the **same scoring engine instance** (the S2-5 formula on the S2-4 matches)
with the same weights and the same reference date. This module has no scoring logic of its own: it
calls the engine twice, checks the tailored CV for keyword stuffing, and subtracts.

* ``delta = optimized_score - original_score``: a plain difference in points, never a relative
  percentage (50 to 60 is +10), and negative if the CV got worse.
* Keyword stuffing lowers the optimized score by a penalty (see ``stuffing.py``) *after* the
  engine has scored it, so the penalty can only ever lower the number, never inflate it.

Privacy: no CV content is logged; log lines hold scores and counts.
"""

import logging
from collections.abc import Callable, Sequence
from datetime import date

from app.core.phrasing import Language
from app.core.scoring import ScoringEngine
from app.core.skills import SkillNormalizer
from app.schemas.cv import CV
from app.schemas.normalized import NormalizedJobPosting
from app.schemas.scoring import ScoringResult
from app.schemas.uplift import ScoreUpliftResult, StuffingReport
from app.services.skills import SkillDictionary, normalize_cv
from app.services.uplift.messages import build_message
from app.services.uplift.stuffing import DEFAULT_STUFFING, StuffingConfig, detect_keyword_stuffing

logger = logging.getLogger(__name__)


def build_uplift(
    original: ScoringResult,
    optimized: ScoringResult,
    stuffing: StuffingReport,
    surfaced: Sequence[str],
    language: Language,
) -> ScoreUpliftResult:
    """The uplift from two scoring results and the stuffing check (pure arithmetic)."""
    final = max(0, optimized.score - stuffing.penalty)
    delta = final - original.score
    return ScoreUpliftResult(
        original_score=original.score,
        optimized_score=final,
        delta=delta,
        score_before_penalty=optimized.score,
        stuffing=stuffing,
        surfaced_skills=list(surfaced),
        optimized_scoring=optimized,
        message=build_message(original.score, final, delta, stuffing, surfaced, language),
    )


class UpliftService:
    """Scores the original and the tailored CV with one engine and measures the difference."""

    def __init__(
        self,
        scoring: ScoringEngine,
        normalizer: SkillNormalizer,
        *,
        stuffing: StuffingConfig = DEFAULT_STUFFING,
        dictionary: SkillDictionary | None = None,
        today: Callable[[], date] = date.today,
    ) -> None:
        """Create the service.

        Args:
            scoring: The scoring engine of S2-5 (used for both scores).
            normalizer: Puts the skills of both CVs in canonical form (S2-3).
            stuffing: The limits of the keyword-stuffing check.
            dictionary: Synonym dictionary of the stuffing check (the bundled one by default).
            today: Gives the date "Present" means in a CV (replaced in tests).
        """
        self._scoring = scoring
        self._normalizer = normalizer
        self._stuffing = stuffing
        self._dictionary = dictionary if dictionary is not None else SkillDictionary.bundled()
        self._today = today

    async def measure(
        self,
        job: NormalizedJobPosting,
        original: CV,
        optimized: CV,
        *,
        surfaced: Sequence[str] = (),
        language: Language = "tr",
        as_of: date | None = None,
    ) -> ScoreUpliftResult:
        """Score ``original`` and ``optimized`` against ``job`` and return the uplift.

        ``surfaced`` names the skills that were added to ``optimized``'s skills list (reported,
        not scored differently). ``as_of`` is the reference date of both scores (read once).
        """
        day = as_of or self._today()
        before = await self._scoring.score(
            job, await normalize_cv(original, self._normalizer), language=language, as_of=day
        )
        after = await self._scoring.score(
            job, await normalize_cv(optimized, self._normalizer), language=language, as_of=day
        )
        stuffing = detect_keyword_stuffing(
            original,
            optimized,
            [*job.posting.mandatory_skills, *job.posting.preferred_skills],
            self._dictionary,
            self._stuffing,
        )
        result = build_uplift(before, after, stuffing, surfaced, language)
        logger.info(
            "uplift original=%d optimized=%d delta=%d surfaced=%d stuffed=%d penalty=%d where=%s",
            result.original_score,
            result.optimized_score,
            result.delta,
            len(surfaced),
            len(stuffing.keywords),
            stuffing.penalty,
            # places and counts only (never the keyword): which part of the CV repeats too much
            ",".join(f"{item.where}:{item.mentions}>{item.allowed}" for item in stuffing.keywords)
            or "-",
        )
        return result
