"""One attempt at tailoring: build the prompt, ask the model for an :class:`OptimizedCV`.

This is the generation half of the loop (S3-1). It checks nothing: whether the answer follows the
rules and invents nothing is decided by the validators, and what happens when it does not
(feedback, retries, fallback) by the ``TailoringService``. Keeping the two apart means the prompt
and the schema can change without touching the loop, and the loop can be tested with a scripted
generator.

The model gets the CV (without contact details), the job posting and the gap analysis; on a retry,
also ``feedback``: why the previous answer was rejected.

Privacy: the CV, the posting and the answer are never logged. Log lines hold counts only.
"""

import logging
import time
from collections.abc import Sequence

from app.core.llm import ILLMProvider
from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.optimization import OptimizedCV
from app.schemas.scoring import ScoringResult
from app.services.optimization.context import cv_context, gap_context, job_context
from app.services.optimization.guards import forbidden_terms, usable_keywords
from app.services.optimization.preservation import summary_must_keep
from app.services.optimization.prompts import OPTIMIZATION_SYSTEM_PROMPT, build_user_message
from app.services.skills import SkillDictionary

logger = logging.getLogger(__name__)


class LLMCVGenerator:
    """Asks an LLM provider for a tailored version of a CV. See the module docstring."""

    def __init__(self, llm: ILLMProvider, *, dictionary: SkillDictionary | None = None) -> None:
        """Create the generator.

        Args:
            llm: The LLM provider (injected; only the ``ILLMProvider`` interface is used).
            dictionary: Synonym dictionary used to recognize other names of a lacking skill
                (the bundled one by default).
        """
        self._llm = llm
        self._dictionary = dictionary if dictionary is not None else SkillDictionary.bundled()

    async def generate(
        self, cv: CV, job: JobPosting, scoring: ScoringResult, *, feedback: Sequence[str] = ()
    ) -> OptimizedCV:
        """One structured call. See :class:`app.core.optimization.CVGenerator`."""
        forbidden = forbidden_terms(cv, scoring, self._dictionary)
        usable = usable_keywords(job, forbidden, self._dictionary)
        user = build_user_message(
            cv_context(cv),
            job_context(job),
            gap_context(forbidden, usable, summary_must_keep(cv)),
            feedback,
        )
        started = time.perf_counter()
        result = await self._llm.generate_structured(
            system=OPTIMIZATION_SYSTEM_PROMPT, user=user, schema=OptimizedCV
        )
        logger.info(
            "cv_generated duration_ms=%d positions=%d projects=%d bullets=%d forbidden=%d "
            "feedback=%d",
            int((time.perf_counter() - started) * 1000),
            len(result.content.work_experience),
            len(result.content.projects),
            sum(len(entry.bullet_points) for entry in result.content.entries()),
            len(forbidden),
            len(feedback),
        )
        return result.content
