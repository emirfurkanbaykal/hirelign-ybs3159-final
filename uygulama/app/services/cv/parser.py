"""CV parser that asks an LLM to extract the CV text into the CV schema.

Flow of :meth:`LLMCVParser.parse`:

1. Cheap checks before any LLM call: blank or very short text and over-long text are
   rejected (``CVTextTooShortError`` / ``CVTextTooLongError``).
2. The LLM provider is asked for a :class:`CVExtraction` (structured output, so the
   answer already follows the JSON schema and the S1-2 validators).
3. If the answer is unusable (schema/validator violation, refusal, empty answer, or "a
   CV" without any content) the request is repeated with the reasons added to the
   message, up to ``max_retries`` times (``tenacity``).
4. ``is_cv=false`` is final: ``CVNotACVError``, no retry.

LLM infrastructure errors (provider down, bad credentials) are *not* retried here: the
provider already retries temporary failures, and they pass through unchanged.

Privacy: the CV text and the parsed CV are never logged. Log lines contain counts and
durations only.
"""

import logging
import time

from tenacity import (
    AsyncRetrying,
    RetryCallState,
    retry_if_exception_type,
    stop_after_attempt,
    wait_none,
)

from app.core.cv import (
    CVExtractionFailedError,
    CVNotACVError,
    CVTextTooLongError,
    CVTextTooShortError,
)
from app.core.llm import ILLMProvider, LLMParsingError
from app.schemas.cv import CV
from app.schemas.cv_extraction import CVExtraction
from app.services.cv.prompts import (
    CV_EXTRACTION_SYSTEM_PROMPT,
    NO_CONTENT_FEEDBACK,
    build_user_message,
)

logger = logging.getLogger(__name__)


class _RejectedAnswer(Exception):
    """Internal signal: the model's answer cannot be used; try again with feedback."""


def has_cv_content(cv: CV) -> bool:
    """``True`` if at least one content section holds something.

    Contact details and a summary alone do not make a CV: without education, work
    experience, skills, projects, certifications or languages there is nothing to match.
    """
    return bool(
        cv.education
        or cv.work_experience
        or cv.projects
        or cv.certifications
        or cv.languages
        or cv.skills.technical_skills
        or cv.skills.soft_skills
    )


def _log_retry(state: RetryCallState) -> None:
    logger.warning("cv_parse_retry attempt=%d", state.attempt_number)


class LLMCVParser:
    """Parses raw CV text into a :class:`~app.schemas.cv.CV` through an LLM provider."""

    def __init__(
        self,
        llm: ILLMProvider,
        *,
        max_retries: int,
        min_chars: int,
        max_chars: int,
    ) -> None:
        """Create the parser.

        Args:
            llm: The LLM provider (injected; only the ``ILLMProvider`` interface is used).
            max_retries: Repeats after the first attempt when an answer is unusable.
            min_chars: Fewer non-whitespace characters than this are "too short".
            max_chars: Longer text is rejected instead of being cut off silently.
        """
        self._llm = llm
        self._max_retries = max_retries
        self._min_chars = min_chars
        self._max_chars = max_chars

    async def parse(self, text: str) -> CV:
        """Extract the CV from ``text``. See :class:`app.core.cv.CVParser`."""
        self._check_length(text)
        started = time.perf_counter()
        feedback: tuple[str, ...] = ()
        attempts = 0

        async def attempt() -> CV:
            nonlocal feedback, attempts
            attempts += 1
            try:
                result = await self._llm.generate_structured(
                    system=CV_EXTRACTION_SYSTEM_PROMPT,
                    user=build_user_message(text, feedback),
                    schema=CVExtraction,
                )
            except LLMParsingError as error:
                feedback = error.issues or (error.message,)
                raise _RejectedAnswer from None

            extraction = result.content
            if not extraction.is_cv:
                raise CVNotACVError(
                    "The text does not appear to be a CV, so nothing was extracted."
                )
            if extraction.cv is None or not has_cv_content(extraction.cv):
                feedback = (NO_CONTENT_FEEDBACK,)
                raise _RejectedAnswer
            return extraction.cv

        retrying = AsyncRetrying(
            stop=stop_after_attempt(self._max_retries + 1),
            retry=retry_if_exception_type(_RejectedAnswer),
            wait=wait_none(),
            before_sleep=_log_retry,
            reraise=True,
        )
        try:
            cv: CV = await retrying(attempt)
        except _RejectedAnswer:
            logger.warning("cv_parse_failed attempts=%d", attempts)
            raise CVExtractionFailedError(
                "The AI model could not produce a valid result for this CV. "
                "Try again, or upload a different file."
            ) from None

        logger.info(
            "cv_parsed attempts=%d duration_ms=%d education=%d work_experience=%d "
            "skills=%d projects=%d certifications=%d languages=%d leadership=%d references=%d",
            attempts,
            int((time.perf_counter() - started) * 1000),
            len(cv.education),
            len(cv.work_experience),
            len(cv.skills.technical_skills) + len(cv.skills.soft_skills),
            len(cv.projects),
            len(cv.certifications),
            len(cv.languages),
            len(cv.leadership_and_volunteering),
            len(cv.references),  # a count only: a reference is a third party's data
        )
        return cv

    def _check_length(self, text: str) -> None:
        readable = len("".join(text.split()))
        if readable < self._min_chars:
            raise CVTextTooShortError(
                f"The text is too short to be a CV (at least {self._min_chars} "
                "characters are needed)."
            )
        if len(text) > self._max_chars:
            raise CVTextTooLongError(
                f"The text is longer than the allowed {self._max_chars} characters."
            )
