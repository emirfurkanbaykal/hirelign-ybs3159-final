"""Interview practice routes: the question pool, more questions on request, feedback on an answer.

Orchestrators: the rules are in ``app.services.interview``. Nothing is stored. The pool is the
same for everyone and holds nothing about a person. The two calls that use the AI service
(``/more`` and ``/feedback``) carry no CV: a category and a level, or one question and the answer
the person typed. The answer is never logged; each call is one usage log, with its tokens.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response

from app.api.dependencies import (
    ConsentedUserDep,
    get_app_settings,
    get_llm_provider,
    get_usage_service,
)
from app.api.guards import masked_ai_failures, time_limit
from app.api.quota import require_quota
from app.core.config import Settings
from app.core.llm import ILLMProvider
from app.schemas.error import ErrorResponse
from app.schemas.interview import (
    AnswerFeedback,
    AnswerFeedbackRequest,
    MoreQuestions,
    MoreQuestionsRequest,
    PoolCategories,
    PoolQuestions,
)
from app.services.interview import InterviewCoach
from app.services.interview.pool import NOTICE, categories, category_of, questions_of
from app.services.interview.sponsors import sponsor_for
from app.services.llm.metered import MeteredLLMProvider
from app.services.usage import UsageService

router = APIRouter(prefix="/api/v1/interview", tags=["interview"])

_READ_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    403: {"model": ErrorResponse, "description": "The privacy policy is not accepted"},
}
_ERRORS: dict[int | str, dict[str, Any]] = {
    **_READ_ERRORS,
    500: {"model": ErrorResponse, "description": "An error of this installation (no API key)"},
    503: {"model": ErrorResponse, "description": "The AI service is unavailable: try again"},
}


@router.get(
    "/pool",
    response_model=PoolCategories,
    summary="The interview question categories",
    responses=_READ_ERRORS,
)
async def pool_categories(user: ConsentedUserDep, response: Response) -> PoolCategories:
    """The categories of the pool, with the skill names that lead to each (for a shortcut from an
    analysis). The same for everyone; nothing about the person is read."""
    response.headers["Cache-Control"] = "private, max-age=300"
    return PoolCategories(categories=categories(), notice=NOTICE)


@router.get(
    "/pool/{category}",
    response_model=PoolQuestions,
    summary="The questions of one category",
    responses={**_READ_ERRORS, 404: {"model": ErrorResponse, "description": "No such category"}},
)
async def pool_questions(
    category: str,
    user: ConsentedUserDep,
    response: Response,
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> PoolQuestions:
    """The hand-written questions of a category, each with the points a good answer contains, and
    the sponsor card of the category when the operator has set one. The card depends on the
    category only, never on the person."""
    info = category_of(category)
    response.headers["Cache-Control"] = "private, max-age=300"
    return PoolQuestions(
        category=info,
        questions=questions_of(category),
        sponsor=sponsor_for(category, settings.sponsors_file),
    )


@router.post(
    "/more",
    response_model=MoreQuestions,
    summary="More questions for a category, written by the AI on request",
    responses=_ERRORS,
    dependencies=[Depends(require_quota)],
)
async def more_questions(
    body: MoreQuestionsRequest,
    response: Response,
    user: ConsentedUserDep,
    settings: Annotated[Settings, Depends(get_app_settings)],
    llm: Annotated[ILLMProvider, Depends(get_llm_provider)],
    usage: Annotated[UsageService, Depends(get_usage_service)],
) -> MoreQuestions:
    """New practice questions for a category and level, none of them on the screen already. They
    are not checked by a person (their `source` is `ai`). Lawful questions only. No CV is sent."""
    with masked_ai_failures():
        async with usage.track("interview_questions", user.id, crm_source="web") as meter:
            coach = InterviewCoach(MeteredLLMProvider(llm, meter))
            with time_limit(settings.match_timeout_seconds):
                result = await coach.more(body)
    response.headers["Cache-Control"] = "no-store"
    return result


@router.post(
    "/feedback",
    response_model=AnswerFeedback,
    summary="Feedback on a typed answer",
    responses=_ERRORS,
    dependencies=[Depends(require_quota)],
)
async def interview_feedback(
    body: AnswerFeedbackRequest,
    response: Response,
    user: ConsentedUserDep,
    settings: Annotated[Settings, Depends(get_app_settings)],
    llm: Annotated[ILLMProvider, Depends(get_llm_provider)],
    usage: Annotated[UsageService, Depends(get_usage_service)],
) -> AnswerFeedback:
    """Which points of a good answer the typed answer covers, what is good, what to change (a wrong
    statement included), and a better order for the same answer. The answer is neither stored nor
    logged."""
    with masked_ai_failures():
        async with usage.track("interview_feedback", user.id, crm_source="web") as meter:
            coach = InterviewCoach(MeteredLLMProvider(llm, meter))
            with time_limit(settings.match_timeout_seconds):
                result = await coach.feedback(body)
    response.headers["Cache-Control"] = "no-store"
    return result
