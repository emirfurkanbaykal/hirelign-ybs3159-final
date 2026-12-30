"""Job posting parser that asks an LLM to extract the candidate requirements from pasted text.

Flow of :meth:`LLMJobPostingParser.parse`:

1. Cheap checks before any LLM call: blank or very short text and over-long text are
   rejected (``JobPostingTextTooShortError`` / ``JobPostingTextTooLongError``).
2. The LLM provider is asked for a :class:`JobPostingExtraction` (structured output, so the
   answer already follows the JSON schema and its validators).
3. If the answer is unusable (schema violation, refusal, empty answer) the request is repeated
   with the reasons added to the message, up to ``max_retries`` times (``tenacity``).
   ``is_job_posting=false`` is final: ``JobPostingNotAJobPostingError``, no retry.
4. Everything the text does not support is removed (:mod:`.grounding`): invented skills and
   invented numbers never reach the matching engine.
5. The reading is checked for signs that it is wrong (:mod:`.plausibility`: sentences instead of
   skills, almost nothing from a long text, far fewer requirements than the last reading of the
   same text). A doubtful reading is asked for again with the reasons. If the last attempt still
   holds a few sentences, they are shown as requirements that are not scored; if it is doubtful in
   any other way the user gets an error, never a score made from it.
6. A posting that states no requirement at all (only company history, benefits, ...) raises
   ``JobPostingNoRequirementsError``. It is not retried: asking again would only push the model
   to invent something, and the real-time form should answer fast.

A reading that passed is kept for a while (:mod:`.cache`, in the memory of the process only): the
same text is not read twice, so the same posting cannot give two different lists of requirements.

The text comes from the user (pasted into the form); nothing is ever fetched from a job
board. LLM infrastructure errors are *not* retried here: the provider already retries
temporary failures, and they pass through unchanged.

Privacy: the posting text and the parsed result are never logged. Log lines contain counts
and durations only.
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

from app.core.job_posting import (
    JobPostingExtractionFailedError,
    JobPostingNoRequirementsError,
    JobPostingNotAJobPostingError,
    JobPostingTextTooLongError,
    JobPostingTextTooShortError,
)
from app.core.llm import ILLMProvider, LLMParsingError
from app.core.text import fold
from app.schemas.job_posting import JobPosting
from app.schemas.job_posting_extraction import JobPostingExtraction
from app.services.job_posting.cache import ReadingCache, reading_key
from app.services.job_posting.departments import join_departments
from app.services.job_posting.examples import group_examples
from app.services.job_posting.grounding import GroundingResult, ground_posting
from app.services.job_posting.optional_items import add_interests, demote_optional
from app.services.job_posting.plausibility import (
    reading_problems,
    sentence_places,
    set_sentences_aside,
)
from app.services.job_posting.prompts import (
    JOB_POSTING_SYSTEM_PROMPT,
    MISSING_POSTING_FEEDBACK,
    build_user_message,
)
from app.services.job_posting.sections import drop_out_of_context, drop_repeated, split_duties
from app.services.job_posting.swapped_headings import put_headings_right

logger = logging.getLogger(__name__)


class _RejectedAnswer(Exception):
    """Internal signal: the model's answer cannot be used; try again with feedback."""


def _log_retry(state: RetryCallState) -> None:
    logger.warning("job_posting_parse_retry attempt=%d", state.attempt_number)


class LLMJobPostingParser:
    """Parses raw job posting text into a :class:`~app.schemas.job_posting.JobPosting`."""

    def __init__(
        self,
        llm: ILLMProvider,
        *,
        max_retries: int,
        min_chars: int,
        max_chars: int,
        cache: ReadingCache | None = None,
        context_filter: bool = True,
    ) -> None:
        """Create the parser.

        Args:
            llm: The LLM provider (injected; only the ``ILLMProvider`` interface is used).
            max_retries: Repeats after the first attempt when an answer is unusable.
            min_chars: Fewer non-whitespace characters than this are "too short".
            max_chars: Longer text is rejected instead of being cut off silently.
            cache: Where the readings are kept for the same text (``None``: every text is read
                again, as in a script or a test).
            context_filter: Drop names that only the company text or the benefits carry.
        """
        self._llm = llm
        self._max_retries = max_retries
        self._min_chars = min_chars
        self._max_chars = max_chars
        self._context_filter = context_filter
        self._cache = cache

    async def parse(self, text: str) -> JobPosting:
        """Extract the requirements from ``text`` (see ``JobPostingParser``)."""
        self._check_length(text)
        key = reading_key(text)
        if self._cache is not None:
            remembered = self._cache.get(key)
            if remembered is not None:
                logger.info(
                    "job_posting_reused mandatory=%d preferred=%d soft=%d",
                    len(remembered.mandatory_skills),
                    len(remembered.preferred_skills),
                    len(remembered.soft_skills),
                )
                return remembered
        text = put_headings_right(text)
        previous_count = self._cache.last_count(key) if self._cache is not None else None
        started = time.perf_counter()
        feedback: tuple[str, ...] = ()
        attempts = 0

        async def attempt() -> GroundingResult:
            nonlocal feedback, attempts
            attempts += 1
            try:
                result = await self._llm.generate_structured(
                    system=JOB_POSTING_SYSTEM_PROMPT,
                    user=build_user_message(text, feedback),
                    schema=JobPostingExtraction,
                )
            except LLMParsingError as error:
                feedback = error.issues or (error.message,)
                # Field paths and short reasons only (never the model's words or the text).
                logger.warning(
                    "job_posting_answer_rejected attempt=%d issues=%s",
                    attempts,
                    "; ".join(feedback)[:400],
                )
                raise _RejectedAnswer from None

            extraction = result.content
            if not extraction.is_job_posting:
                raise JobPostingNotAJobPostingError(
                    "The text does not appear to be a job posting, so nothing was extracted."
                )
            if extraction.job_posting is None:  # the schema makes this unreachable; be safe
                feedback = (MISSING_POSTING_FEEDBACK,)
                raise _RejectedAnswer
            checked = ground_posting(extraction.job_posting, text)
            doubts = reading_problems(text, checked.posting, previous_count)
            if doubts:
                places = sentence_places(checked.posting)
                logger.warning(
                    "job_posting_reading_doubtful attempt=%d reasons=%s long_items=%s",
                    attempts,
                    ",".join(sorted({code for code, _ in doubts})),
                    ",".join(f"{place}:{words}" for place, words in places) or "-",
                )
                if attempts > self._max_retries:
                    rest = set_sentences_aside(checked.posting)
                    if rest is not None and not reading_problems(text, rest, previous_count):
                        logger.warning("job_posting_long_items_moved items=%d", len(places))
                        return GroundingResult(rest, checked.removed)
                feedback = tuple(instruction for _, instruction in doubts)
                raise _RejectedAnswer
            return checked

        retrying = AsyncRetrying(
            stop=stop_after_attempt(self._max_retries + 1),
            retry=retry_if_exception_type(_RejectedAnswer),
            wait=wait_none(),
            before_sleep=_log_retry,
            reraise=True,
        )
        try:
            grounded: GroundingResult = await retrying(attempt)
        except _RejectedAnswer:
            logger.warning("job_posting_parse_failed attempts=%d", attempts)
            raise JobPostingExtractionFailedError(
                "The AI model could not produce a valid result for this job posting. "
                "Try again in a moment."
            ) from None

        # After the checks of the reading: what only the duties name is not a requirement.
        posting, duties_only, duty_names = split_duties(grounded.posting, text)
        out_of_context: list[str] = []
        if self._context_filter:
            posting, out_of_context = drop_out_of_context(posting, text)
            posting = drop_repeated(join_departments(posting, text), text)
        posting = add_interests(demote_optional(posting, text), text)
        posting = group_examples(posting, text)
        unique = {fold(name): name for name in reversed([*duty_names, *out_of_context])}
        not_counted = list(reversed(unique.values()))
        posting = posting.model_copy(update={"not_counted": not_counted})
        if not posting.has_requirements:
            logger.info("job_posting_no_requirements removed=%d", grounded.removed)
            raise JobPostingNoRequirementsError(
                "No requirements (skills or years of experience) were found in the text. "
                "Paste the part of the posting that lists the qualifications."
            )
        if self._cache is not None:
            self._cache.put(key, posting)

        logger.info(
            "job_posting_parsed attempts=%d duration_ms=%d mandatory=%d preferred=%d "
            "soft=%d years_found=%d removed=%d duties_only=%d not_counted=%d",
            attempts,
            int((time.perf_counter() - started) * 1000),
            len(posting.mandatory_skills),
            len(posting.preferred_skills),
            len(posting.soft_skills),
            int(posting.minimum_years_of_experience is not None),
            grounded.removed,
            duties_only,
            len(not_counted),
        )
        return posting

    def _check_length(self, text: str) -> None:
        readable = len("".join(text.split()))
        if readable < self._min_chars:
            raise JobPostingTextTooShortError(
                f"The text is too short to be a job posting (at least {self._min_chars} "
                "characters are needed)."
            )
        if len(text) > self._max_chars:
            raise JobPostingTextTooLongError(
                f"The text is longer than the allowed {self._max_chars} characters."
            )
