"""The cover letter loop: generate -> check -> validate -> reject and retry -> or fall back.

The same shape as the CV tailoring loop (S3-3), for a letter:

1. The generator writes three paragraphs (with the feedback of the last rejection).
2. The **same hallucination validator** that guards the CV (S3-2) checks every paragraph against
   the candidate's own CV: no tool, number, year, company or name that the CV does not state. The
   company and the job title of the *posting* are masked first: they are facts about the job, not
   claims about the candidate. The rule checks (structure, brevity, tone, no placeholders, the
   company and the title named, the strongest skills named, none of the lacking skills) run too.
3. A rejection is intercepted and its exact reasons become the feedback of the next attempt
   (tenacity's ``before_sleep`` hook). At most ``max_retries + 1`` attempts, never more.
4. A clean draft is assembled with a fixed salutation, closing and signature.

The skills of the brief are checked *before* the first attempt: scoring may meet a requirement by
meaning, and the posting's wording is then nowhere in the CV, so the validator would refuse every
letter that uses it. Such a skill is named in the CV's own words or left out (``_traceable``).

If every attempt is rejected the loop does not crash and does not return the rejected text: it
returns a plain template letter made only of facts (and checks it with the same validator).
Infrastructure errors raise: they are not the model's fault.

Privacy: the letter is never logged; log lines hold counts and reasons.
"""

import logging
import time
from collections.abc import Mapping, Sequence

from tenacity import (
    AsyncRetrying,
    RetryCallState,
    retry_if_exception_type,
    stop_after_attempt,
    wait_none,
)

from app.core.cover_letter import CoverLetterGenerator
from app.core.llm import LLMParsingError
from app.core.optimization import (
    FabricatedItem,
    HallucinationError,
    HallucinationGuard,
    RuleViolationError,
)
from app.core.phrasing import Language
from app.schemas.cover_letter import (
    CoverLetter,
    CoverLetterDraft,
    CoverLetterResult,
    FallbackReason,
    LetterBrief,
)
from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.scoring import ScoringResult
from app.services.cover_letter.checks import check_draft
from app.services.cover_letter.context import (
    MAX_STRONGEST_SKILLS,
    build_brief,
    is_written_in,
    mask_target,
    own_wording,
    probe_sentence,
    target_hints,
)
from app.services.cover_letter.template import assemble, fallback_paragraphs
from app.services.optimization.tailoring import (
    MAX_ALLOWED_RETRIES,
    rejection_feedback,
    rejection_reason,
)
from app.services.skills import SkillDictionary
from app.services.skills.evidence import cv_text

logger = logging.getLogger(__name__)

MAX_SKILL_CANDIDATES = 20  # matched requirements looked at to find the strongest traceable ones

_REJECTIONS = (HallucinationError, RuleViolationError, LLMParsingError)

WARNINGS: dict[tuple[Language, str], str] = {
    ("tr", "hallucination"): (
        "Yapay zeka, CV'nizde bulunmayan bilgiler eklemeye devam etti ve bu bilgiler engellendi. "
        "Bunun yerine yalnızca CV'nizdeki bilgilere dayanan sade bir mektup gösteriliyor."
    ),
    ("tr", "other"): (
        "Yapay zeka kurallara uygun bir mektup üretemedi. Bunun yerine yalnızca CV'nizdeki "
        "bilgilere dayanan sade bir mektup gösteriliyor."
    ),
    ("tr", "unavailable"): "Güvenli bir ön yazı oluşturulamadı; lütfen daha sonra tekrar deneyin.",
    ("en", "hallucination"): (
        "The AI kept adding information that is not in your CV, and it was blocked. A plain letter "
        "built only from the facts of your CV is shown instead."
    ),
    ("en", "other"): (
        "The AI could not write a letter that follows the rules. A plain letter built only from "
        "the facts of your CV is shown instead."
    ),
    ("en", "unavailable"): "A safe cover letter could not be created; please try again later.",
}


class CoverLetterService:
    """Writes a cover letter with generate -> check -> retry -> fallback."""

    def __init__(
        self,
        generator: CoverLetterGenerator,
        validator: HallucinationGuard,
        *,
        max_retries: int,
        dictionary: SkillDictionary | None = None,
    ) -> None:
        """Create the service.

        Args:
            generator: Writes one draft per call.
            validator: The hallucination validator (S3-2); it cannot be left out.
            max_retries: Repeats after the first attempt (so ``max_retries + 1`` attempts at most).
            dictionary: Synonym dictionary of the checks (the bundled one by default).

        Raises:
            ValueError: ``max_retries`` is negative or above ``MAX_ALLOWED_RETRIES``.
        """
        if not 0 <= max_retries <= MAX_ALLOWED_RETRIES:
            raise ValueError(f"max_retries must be between 0 and {MAX_ALLOWED_RETRIES}")
        self._generator = generator
        self._validator = validator
        self._max_retries = max_retries
        self._dictionary = dictionary if dictionary is not None else SkillDictionary.bundled()

    async def write(
        self,
        cv: CV,
        job: JobPosting,
        scoring: ScoringResult,
        *,
        original: CV | None = None,
        company_name: str | None = None,
        language: Language = "tr",
    ) -> CoverLetterResult:
        """Write the letter (see the module docstring and :class:`CoverLetterWriter`)."""
        truth = original if original is not None else cv
        brief = await self._traceable(
            truth,
            build_brief(
                truth,
                job,
                scoring,
                company_name,
                language,
                self._dictionary,
                limit=MAX_SKILL_CANDIDATES,
            ),
            scoring.met_by,
        )
        truth_text = cv_text(truth)
        started = time.perf_counter()
        feedback: tuple[str, ...] = ()
        also: tuple[str, ...] = ()
        attempts = 0

        async def attempt() -> CoverLetterDraft:
            nonlocal attempts, also
            attempts += 1
            also = ()
            draft = await self._generator.generate(cv, brief, feedback=feedback)
            fabricated = await self._fabrications(truth, draft.paragraphs, brief)
            problems = check_draft(draft, brief, truth_text, self._dictionary)
            if fabricated:
                also = (*target_hints(fabricated, brief), *problems)
                raise HallucinationError(fabricated)
            if problems:
                raise RuleViolationError(problems)
            return draft

        def learn(state: RetryCallState) -> None:
            nonlocal feedback
            error = state.outcome.exception() if state.outcome is not None else None
            feedback = (*rejection_feedback(error), *also)
            logger.warning(
                "cover_letter_rejected attempt=%d reason=%s items=%d",
                state.attempt_number,
                rejection_reason(error),
                len(feedback),
            )

        retrying = AsyncRetrying(
            stop=stop_after_attempt(self._max_retries + 1),
            retry=retry_if_exception_type(_REJECTIONS),
            wait=wait_none(),
            before_sleep=learn,
            reraise=True,
        )
        try:
            draft: CoverLetterDraft = await retrying(attempt)
        except _REJECTIONS as error:
            reason = rejection_reason(error)
            logger.warning("cover_letter_fallback attempts=%d reason=%s", attempts, reason)
            return await self._fallback(cv, truth, brief, attempts, reason)

        letter = assemble(draft.paragraphs, cv, brief, draft.skills_highlighted)
        logger.info(
            "cover_letter_written attempts=%d duration_ms=%d words=%d company=%s",
            attempts,
            int((time.perf_counter() - started) * 1000),
            len(letter.content.split()),
            bool(brief.company_name),
        )
        return CoverLetterResult(status="generated", letter=letter, attempts=attempts)

    async def _traceable(
        self, truth: CV, brief: LetterBrief, met_by: Mapping[str, str]
    ) -> LetterBrief:
        """``brief`` with only skills whose wording the validator accepts for this CV.

        A requirement met by meaning ("veri görselleştirme" by "Plotly") is named by the skill of
        the CV that met it (``met_by``), when the CV itself writes that skill.
        """
        kept: list[str] = []
        for skill in brief.strongest_skills:
            if len(kept) == MAX_STRONGEST_SKILLS:
                break
            wording: str | None = skill
            # The validator lets general skills of the dictionary ("business intelligence") pass in
            # a sentence, so a known skill the CV does not name is not put to it at all.
            if not is_written_in(skill, truth, self._dictionary) and (
                self._dictionary.lookup(skill) is not None
                or await self._invented(truth, probe_sentence(skill))
            ):
                wording = own_wording(skill, truth)
                met = met_by.get(skill)
                if wording is None and met and await self._own_words(met, truth):
                    wording = met
            if wording is not None and wording not in kept:
                kept.append(wording)
        logger.info(
            "cover_letter_skills matched=%d traceable=%d", len(brief.strongest_skills), len(kept)
        )
        return brief.model_copy(update={"strongest_skills": kept})

    async def _own_words(self, skill: str, truth: CV) -> bool:
        return is_written_in(skill, truth, self._dictionary) and not await self._invented(
            truth, probe_sentence(skill)
        )

    async def _invented(self, truth: CV, text: str) -> list[FabricatedItem]:
        """What ``text`` states that the candidate's CV does not (the S3-2 validator)."""
        container = truth.model_copy(deep=True)
        container.summary = text
        try:
            await self._validator.validate(truth, container)
        except HallucinationError as error:
            return list(error.fabricated)
        return []

    async def _fabrications(
        self, truth: CV, paragraphs: Sequence[str], brief: LetterBrief
    ) -> list[FabricatedItem]:
        """What the paragraphs state that the candidate's CV does not (the S3-2 validator)."""
        found: list[FabricatedItem] = []
        for number, paragraph in enumerate(paragraphs, start=1):
            found += [
                FabricatedItem(item.kind, item.value, f"paragraph {number}", item.expected)
                for item in await self._invented(truth, mask_target(paragraph, brief))
            ]
        return found

    async def _fallback(
        self, cv: CV, truth: CV, brief: LetterBrief, attempts: int, reason: FallbackReason
    ) -> CoverLetterResult:
        """The plain template letter, checked with the same validator.

        If the validator refuses the letter with the skills, the one that names none is tried.
        """
        kind = "hallucination" if reason == "hallucination" else "other"
        paragraphs = fallback_paragraphs(cv, brief)
        refused = await self._fabrications(truth, paragraphs, brief)
        if refused and brief.strongest_skills:
            logger.warning("cover_letter_template_without_skills items=%d", len(refused))
            brief = brief.model_copy(update={"strongest_skills": []})
            paragraphs = fallback_paragraphs(cv, brief)
            refused = await self._fabrications(truth, paragraphs, brief)
        if refused:
            logger.warning("cover_letter_unavailable attempts=%d", attempts)
            return CoverLetterResult(
                status="unavailable",
                attempts=attempts,
                warning=WARNINGS[(brief.language, "unavailable")],
                fallback_reason=reason,
            )
        letter: CoverLetter = assemble(paragraphs, cv, brief, brief.strongest_skills[:4])
        return CoverLetterResult(
            status="fallback",
            letter=letter,
            attempts=attempts,
            warning=WARNINGS[(brief.language, kind)],
            fallback_reason=reason,
        )
