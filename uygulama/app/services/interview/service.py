"""Interview practice: more questions for a category, feedback on one typed answer.

Two structured calls, one per request. Nothing is stored and nothing the person wrote is logged:
the log lines hold counts. The model is checked after it answers (the prompt is not the only
defence): a question about a protected matter is dropped, a question already on the screen or in
the pool is dropped, an outline line that brings a number the answer does not have is dropped,
and lengths are trimmed.
"""

import hashlib
import logging
import re
import time
from typing import cast

from app.core.llm import ILLMProvider, LLMParsingError
from app.schemas.interview import (
    AnswerFeedback,
    AnswerFeedbackRequest,
    FeedbackDraft,
    LengthHint,
    Level,
    MoreQuestions,
    MoreQuestionsRequest,
    PointCheck,
    PoolQuestion,
    QuestionKind,
    QuestionsDraft,
)
from app.services.interview.pool import questions_of, title_of
from app.services.interview.prompts import (
    feedback_message,
    feedback_prompt,
    questions_message,
    questions_prompt,
)

logger = logging.getLogger(__name__)

SHORT_WORDS = 40
LONG_WORDS = 400
MAX_POINTS_KEPT = 5
# Matters a fair interview does not ask about (stems, lower case, Turkish and English).
_PROTECTED = re.compile(
    r"medeni|evli|evlen|bekar|nişanl|çocu[kğ]|hamile|gebe|doğum izni|dini|dinin|inanc|inanç|"
    r"kaç yaşında|yaşın|etnik|kökenin|sağlık durum|engelli|engelin|askerlik|"
    r"married|marital|spouse|pregnan|children|kids|religio|how old|your age|ethnic|"
    r"disabilit|health condition|military service",
    re.IGNORECASE,
)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_BRACKETS = re.compile(r"\[[^\]]*\]")


def _cut(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _key(text: str) -> str:
    return " ".join(text.casefold().split())


def protected_matter(text: str) -> bool:
    return bool(_PROTECTED.search(text))


def words(text: str) -> int:
    return len(text.split())


def length_hint(count: int) -> LengthHint:
    if count < SHORT_WORDS:
        return "short"
    return "long" if count > LONG_WORDS else "ok"


def invented_numbers(line: str, answer: str) -> bool:
    """True if the line (outside its [placeholders]) has a number the answer does not have."""
    known = {n.replace(",", ".") for n in _NUMBER.findall(answer)}
    return any(n.replace(",", ".") not in known for n in _NUMBER.findall(_BRACKETS.sub("", line)))


def _question_id(category: str, text: str) -> str:
    return f"ai-{category}-{hashlib.sha1(_key(text).encode()).hexdigest()[:8]}"  # noqa: S324


class InterviewCoach:
    """Asks the model for more questions and for feedback, and checks what it gives back."""

    def __init__(self, llm: ILLMProvider) -> None:
        self._llm = llm

    async def more(self, request: MoreQuestionsRequest) -> MoreQuestions:
        topic = title_of(request.category)
        pool_texts = [item.question for item in questions_of(request.category)]
        asked = [_cut(text, 400) for text in [*request.exclude, *pool_texts]]
        known = {_key(text) for text in asked}
        system = questions_prompt(topic, request.count, request.level, request.language)
        message = questions_message(asked)
        started = time.perf_counter()
        kept: list[PoolQuestion] = []
        dropped = 0
        for _attempt in range(2):  # one more try if nothing usable is left
            draft = (
                await self._llm.generate_structured(
                    system=system, user=message, schema=QuestionsDraft
                )
            ).content
            seen = set(known)
            kept, dropped = [], 0
            for item in draft.questions:
                text = _cut(item.question, 400)
                points = [_cut(p, 240) for p in item.points if p.strip()][:MAX_POINTS_KEPT]
                if not text or _key(text) in seen or protected_matter(text) or len(points) < 2:
                    dropped += 1
                    continue
                seen.add(_key(text))
                kept.append(
                    PoolQuestion(
                        id=_question_id(request.category, text),
                        category=request.category,
                        level=cast(Level, request.level or item.level),
                        kind=cast(QuestionKind, item.kind),
                        question=text,
                        points=points,
                        source="ai",
                    )
                )
                if len(kept) == request.count:
                    break
            if kept:
                break
        if not kept:
            raise LLMParsingError("The model gave no usable interview questions.")
        logger.info(
            "interview_more duration_ms=%d category=%s asked=%d kept=%d dropped=%d excluded=%d",
            int((time.perf_counter() - started) * 1000),
            request.category,
            request.count,
            len(kept),
            dropped,
            len(request.exclude),
        )
        return MoreQuestions(questions=kept)

    async def feedback(self, request: AnswerFeedbackRequest) -> AnswerFeedback:
        started = time.perf_counter()
        references = [_cut(point, 300) for point in request.points if point.strip()]
        draft: FeedbackDraft = (
            await self._llm.generate_structured(
                system=feedback_prompt(title_of(request.category), request.language),
                user=feedback_message(request.question, request.answer, references),
                schema=FeedbackDraft,
            )
        ).content
        outline = [_cut(line, 240) for line in draft.outline if line.strip()][:5]
        honest = [line for line in outline if not invented_numbers(line, request.answer)]
        checks = [
            PointCheck(
                point=reference,
                covered=draft.points[index].covered if index < len(draft.points) else False,
                note=_cut(draft.points[index].note, 300) if index < len(draft.points) else "",
            )
            for index, reference in enumerate(references)
        ]
        count = words(request.answer)
        result = AnswerFeedback(
            points=checks,
            covered_count=sum(check.covered for check in checks),
            strengths=[_cut(x, 240) for x in draft.strengths][:3],
            improvements=[_cut(x, 240) for x in draft.improvements][:4],
            overall=min(5, max(1, draft.overall)),
            outline=honest,
            word_count=count,
            length_hint=length_hint(count),
        )
        logger.info(
            "interview_feedback duration_ms=%d category=%s words=%d points=%d/%d overall=%d "
            "outline_dropped=%d",
            int((time.perf_counter() - started) * 1000),
            request.category,
            count,
            result.covered_count,
            len(checks),
            result.overall,
            len(outline) - len(honest),
        )
        return result
