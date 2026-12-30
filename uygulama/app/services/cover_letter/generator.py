"""One attempt at the three paragraphs of a cover letter. It checks nothing.

The checks and the retry loop live in :mod:`app.services.cover_letter.service`; this only builds
the prompt (the CV without contact details, and the brief) and asks the model for a
:class:`CoverLetterDraft`. Privacy: neither the CV nor the letter is logged; log lines hold counts.
"""

import logging
import time
from collections.abc import Sequence

from app.core.llm import ILLMProvider
from app.schemas.cover_letter import CoverLetterDraft, LetterBrief
from app.schemas.cv import CV
from app.services.cover_letter.prompts import LETTER_SYSTEM_PROMPT, build_user_message
from app.services.optimization.context import cv_context

logger = logging.getLogger(__name__)


class LLMCoverLetterGenerator:
    """Asks an LLM provider for the paragraphs of a cover letter."""

    def __init__(self, llm: ILLMProvider) -> None:
        self._llm = llm

    async def generate(
        self, cv: CV, brief: LetterBrief, *, feedback: Sequence[str] = ()
    ) -> CoverLetterDraft:
        """One structured call. See :class:`app.core.cover_letter.CoverLetterGenerator`."""
        user = build_user_message(cv_context(cv), brief.model_dump(mode="json"), feedback)
        started = time.perf_counter()
        result = await self._llm.generate_structured(
            system=LETTER_SYSTEM_PROMPT, user=user, schema=CoverLetterDraft
        )
        logger.info(
            "cover_letter_generated duration_ms=%d words=%d skills=%d feedback=%d",
            int((time.perf_counter() - started) * 1000),
            sum(len(paragraph.split()) for paragraph in result.content.paragraphs),
            len(brief.strongest_skills),
            len(feedback),
        )
        return result.content
