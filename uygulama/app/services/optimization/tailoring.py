"""The tailoring loop: generate -> validate -> reject and retry with feedback -> or fall back.

``TailoringService`` wires the generation step (S3-1) to the validators (S3-2) and owns the retry
loop (``tenacity``). One attempt:

1. The generator asks the model for a tailored CV (with the feedback of the last rejection).
2. **Immediately**, before anything is returned or merged, the answer goes through the
   ``HallucinationValidator`` (nothing may be stated that the original CV does not state) and the
   rule checks of the prompt (structure, numbers, tone, the skills the candidate lacks).
3. A rejection (``HallucinationError``, ``RuleViolationError``, or an answer that does not even
   match the schema) is intercepted: its exact reasons become the feedback of the next attempt
   ("you hallucinated the tool 'Kafka'...") through tenacity's ``before_sleep`` hook.
4. A clean answer ends the loop at once. It is merged into the original CV.
5. **Sentence level (S8-3).** If every attempt is rejected, the rejected places are found
   (the summary, one bullet point, one position) and only those go back to the original text; the
   rest of the last answer is kept and checked again. Only a problem that belongs to no sentence
   (a skill list, a changed company) sends the whole CV back (``status="fallback"``).
6. **Preservation check (S7-2).** The merged CV must still hold every number, date and section of
   the original (and the skills its summary names). What it lost goes back to its original text,
   per item (the summary, one position, one section): a lost "30 %" costs that position its
   rewrite, not the whole CV, and not silently: ``fallback_items`` counts them. No retry is spent
   on it. The merged CV is then validated a last time before it is returned.

**Hard limits.** ``stop_after_attempt(max_retries + 1)``: the model is asked at most
``max_retries + 1`` times, never more (``OPTIMIZE_MAX_RETRIES``, at most 5). There is no
unbounded loop and no wait between attempts.

**Graceful degradation.** If every attempt is rejected, the loop does not crash and does not return
the rejected data: it returns the original CV, untouched, with a warning (``status="fallback"``).
Only infrastructure errors (provider down, bad credentials) raise: they are not the model's
fault, so they are not hidden behind a fallback.

Privacy: no CV content and nothing the model wrote is logged; log lines hold counts and reasons.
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

from app.core.llm import LLMParsingError
from app.core.optimization import (
    CVGenerator,
    HallucinationError,
    HallucinationGuard,
    RuleViolationError,
    kind_counts,
)
from app.core.phrasing import Language
from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.optimization import OptimizedCV
from app.schemas.scoring import ScoringResult
from app.schemas.tailoring import FallbackReason, TailoringResult
from app.services.optimization.guards import MAX_KEYWORD_MENTIONS, check_output
from app.services.optimization.merge import apply_optimization, has_text_to_rewrite, untouched
from app.services.optimization.preservation import (
    preservation_check,
    reflect_fallback,
    restore_missing,
)
from app.services.optimization.salvage import salvage_answer
from app.services.skills import SkillDictionary

logger = logging.getLogger(__name__)

MAX_ALLOWED_RETRIES = 5  # the settings allow no more: a runaway loop costs real money

# What makes the loop try again. Anything else (the provider is down...) is not retried here.
_REJECTIONS = (HallucinationError, RuleViolationError, LLMParsingError)

FALLBACK_WARNINGS: dict[tuple[Language, bool], str] = {
    ("tr", True): (
        "CV'n bu ilana göre otomatik olarak uyarlanamadı: yapay zeka, CV'nde bulunmayan "
        "bilgiler eklemeye devam etti ve bu bilgiler engellendi. Güvenliğin için orijinal, "
        "değiştirilmemiş CV'n gösteriliyor."
    ),
    ("tr", False): (
        "CV'n bu ilana göre otomatik olarak uyarlanamadı: yapay zeka kurallara uygun bir sonuç "
        "üretemedi. Orijinal, değiştirilmemiş CV'n gösteriliyor."
    ),
    ("en", True): (
        "Your CV could not be tailored to this job automatically: the AI kept adding information "
        "that is not in your CV, and it was blocked. For your safety, your original, unchanged CV "
        "is shown."
    ),
    ("en", False): (
        "Your CV could not be tailored to this job automatically: the AI could not produce a "
        "result that follows the rules. Your original, unchanged CV is shown."
    ),
}


def rejection_reason(error: BaseException | None) -> FallbackReason:
    if isinstance(error, HallucinationError):
        return "hallucination"
    if isinstance(error, RuleViolationError):
        return "rule_violation"
    return "invalid_output"


def rejection_feedback(error: BaseException | None) -> tuple[str, ...]:
    """Why an answer was rejected, as lines for the next prompt."""
    if isinstance(error, HallucinationError):
        return tuple(error.feedback())
    if isinstance(error, RuleViolationError):
        return error.problems
    if isinstance(error, LLMParsingError):
        return error.issues or (error.message,)
    return ()


class TailoringService:
    """Tailors a CV to a job posting with generate -> validate -> retry -> fallback."""

    def __init__(
        self,
        generator: CVGenerator,
        validator: HallucinationGuard,
        *,
        max_retries: int,
        dictionary: SkillDictionary | None = None,
        max_keyword_mentions: int = MAX_KEYWORD_MENTIONS,
    ) -> None:
        """Create the service.

        Args:
            generator: Produces one tailored answer per call (S3-1).
            validator: The hallucination validator (S3-2); it cannot be left out.
            max_retries: Repeats after the first attempt (so ``max_retries + 1`` attempts at most).
            dictionary: Synonym dictionary of the rule checks (the bundled one by default).
            max_keyword_mentions: How often a job keyword may be named in one place (S8-3b).

        Raises:
            ValueError: ``max_retries`` is negative or above ``MAX_ALLOWED_RETRIES``.
        """
        if not 0 <= max_retries <= MAX_ALLOWED_RETRIES:
            raise ValueError(f"max_retries must be between 0 and {MAX_ALLOWED_RETRIES}")
        self._generator = generator
        self._validator = validator
        self._max_retries = max_retries
        self._dictionary = dictionary if dictionary is not None else SkillDictionary.bundled()
        self._max_mentions = max_keyword_mentions

    async def tailor(
        self, cv: CV, job: JobPosting, scoring: ScoringResult, *, language: Language = "tr"
    ) -> TailoringResult:
        """Tailor ``cv`` to ``job`` (see the module docstring and :class:`CVTailor`)."""
        if not has_text_to_rewrite(cv):
            logger.info("cv_tailoring_skipped reason=nothing_to_rewrite")
            return TailoringResult(
                status="unchanged", cv=cv.model_copy(deep=True), optimized=untouched(cv), attempts=0
            )

        started = time.perf_counter()
        feedback: tuple[str, ...] = ()
        also: tuple[str, ...] = ()  # rule problems found next to a hallucination
        attempts = 0
        last: OptimizedCV | None = None  # the answer of the attempt that is being checked

        async def attempt() -> tuple[OptimizedCV, CV, list[str]]:
            nonlocal attempts, also, last
            attempts += 1
            also = ()
            last = None
            generated = await self._generator.generate(cv, job, scoring, feedback=feedback)
            last = generated

            # Straight to the validators: nothing is merged or returned before they have spoken.
            hallucination: HallucinationError | None = None
            try:
                await self._validator.validate_optimized(cv, generated)
            except HallucinationError as error:
                hallucination = error
            problems = check_output(
                generated, cv, job, scoring, self._dictionary, self._max_mentions
            )
            if hallucination is not None:
                also = tuple(problems)
                raise hallucination
            if problems:
                raise RuleViolationError(problems)

            merged = apply_optimization(cv, generated)
            final, restored = restore_missing(cv, merged, preservation_check(cv, merged))
            if restored:
                generated = reflect_fallback(generated, cv, restored)
            await self._validator.validate(cv, final)  # the last barrier, on what is returned
            return generated, final, restored

        def learn(state: RetryCallState) -> None:
            """Turn the rejection into the feedback of the next attempt."""
            nonlocal feedback
            error = state.outcome.exception() if state.outcome is not None else None
            feedback = (*rejection_feedback(error), *also)
            kinds = kind_counts(error.fabricated) if isinstance(error, HallucinationError) else ""
            logger.warning(
                "cv_tailoring_rejected attempt=%d reason=%s items=%d%s",
                state.attempt_number,
                rejection_reason(error),
                len(feedback),
                f" kinds={kinds}" if kinds else "",
            )

        retrying = AsyncRetrying(
            stop=stop_after_attempt(self._max_retries + 1),
            retry=retry_if_exception_type(_REJECTIONS),
            wait=wait_none(),
            before_sleep=learn,
            reraise=True,
        )
        try:
            answer: tuple[OptimizedCV, CV, list[str]] = await retrying(attempt)
        except _REJECTIONS as error:
            reason = rejection_reason(error)
            if last is not None:
                kept = await salvage_answer(
                    cv,
                    job,
                    scoring,
                    last,
                    error,
                    also,
                    self._validator,
                    self._dictionary,
                    max_keyword_mentions=self._max_mentions,
                )
                if kept is not None:
                    optimized, tailored, units = kept
                    logger.info(
                        "cv_tailoring_salvaged attempts=%d reverted=%d where=%s",
                        attempts,
                        len(units),
                        ",".join(units),
                    )
                    return TailoringResult(
                        status="optimized",
                        cv=tailored,
                        optimized=optimized,
                        attempts=attempts,
                        fallback_items=len(units),
                        fallback_where=tuple(units),
                    )
            logger.warning("cv_tailoring_fallback attempts=%d reason=%s", attempts, reason)
            return TailoringResult(
                status="fallback",
                cv=cv.model_copy(deep=True),
                optimized=None,
                attempts=attempts,
                warning=FALLBACK_WARNINGS[(language, reason == "hallucination")],
                fallback_reason=reason,
            )

        optimized, tailored, restored = answer
        restored_items = len(restored)
        logger.info(
            "cv_tailored attempts=%d duration_ms=%d positions=%d projects=%d bullets=%d "
            "fallback_items=%d where=%s",
            attempts,
            int((time.perf_counter() - started) * 1000),
            len(optimized.work_experience),
            len(optimized.projects),
            sum(len(entry.bullet_points) for entry in optimized.entries()),
            restored_items,
            ",".join(restored) or "-",  # places only, never the text
        )
        return TailoringResult(
            status="optimized",
            cv=tailored,
            optimized=optimized,
            attempts=attempts,
            fallback_items=restored_items,
            fallback_where=tuple(restored),
        )
