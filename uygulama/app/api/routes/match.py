"""Match routes: ``/analyze`` (CV against a job) and ``/optimize`` (tailored CV and letter).

These are orchestrators: they wire the services of Sprint 2 and Sprint 3 and hold no rule of their
own (the traffic-light gate, the scoring and the tailoring are in ``app.services``). What is here
is the edge: the token, the cost of the call, the deadline, and what an error looks like.

Nothing is stored. The CV, the posting, the optimized CV and the letter exist in the request and
the answer; the database learns only what the call cost.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response

from app.api.dependencies import (
    AnalysisCacheDep,
    ConsentedUserDep,
    PostingCacheDep,
    get_app_settings,
    get_embedding_provider,
    get_llm_provider,
    get_usage_service,
)
from app.api.guards import masked_ai_failures, time_limit
from app.api.quota import require_quota
from app.core.config import Settings
from app.core.embeddings import EmbeddingProvider
from app.core.llm import ILLMProvider
from app.schemas.error import ErrorResponse
from app.schemas.match import AnalyzeRequest, AnalyzeResponse, OptimizeRequest, OptimizeResponse
from app.services.llm.metered import MeteredLLMProvider
from app.services.match import build_match_analyzer, build_match_optimizer
from app.services.match.decisions import recall_decisions
from app.services.usage import UsageService

router = APIRouter(prefix="/api/v1/match", tags=["match"])

_COMMON_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    413: {"model": ErrorResponse, "description": "The request is too large"},
    422: {"model": ErrorResponse, "description": "The CV or the posting cannot be used"},
    500: {
        "model": ErrorResponse,
        "description": "An error of this installation (for example no API key)",
    },
    503: {"model": ErrorResponse, "description": "The AI service is unavailable: try again"},
}


@router.post(
    "/analyze",
    response_model=AnalyzeResponse,
    summary="Score a CV against a job posting",
    responses=_COMMON_ERRORS,
    dependencies=[Depends(require_quota)],
)
async def analyze_match(
    body: AnalyzeRequest,
    response: Response,
    user: ConsentedUserDep,
    settings: Annotated[Settings, Depends(get_app_settings)],
    llm: Annotated[ILLMProvider, Depends(get_llm_provider)],
    embeddings: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
    usage: Annotated[UsageService, Depends(get_usage_service)],
    postings: PostingCacheDep,
) -> AnalyzeResponse:
    """Read the posting, normalize the skills, match them to the CV and score it.

    The answer holds the posting as it was read (send it to ``/optimize``), the score with the gaps
    to close, and the traffic light (``optimization_allowed``).
    """
    with masked_ai_failures():
        async with usage.track("match_analyze", user.id) as meter:
            analyzer = build_match_analyzer(
                settings, MeteredLLMProvider(llm, meter), embeddings, posting_cache=postings
            )
            with time_limit(settings.match_timeout_seconds):
                result = await analyzer.analyze(body.cv, body.job_text, language=body.language)
    response.headers["Cache-Control"] = "no-store"  # it is a person's CV
    return result


@router.post(
    "/optimize",
    response_model=OptimizeResponse,
    summary="Optimize a CV for a job posting",
    responses={
        **_COMMON_ERRORS,
        422: {
            "model": ErrorResponse,
            "description": "The CV or the posting cannot be used",
        },
    },
    dependencies=[Depends(require_quota)],
)
async def optimize_match(
    body: OptimizeRequest,
    response: Response,
    user: ConsentedUserDep,
    settings: Annotated[Settings, Depends(get_app_settings)],
    llm: Annotated[ILLMProvider, Depends(get_llm_provider)],
    embeddings: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
    usage: Annotated[UsageService, Depends(get_usage_service)],
    analyses: AnalysisCacheDep,
) -> OptimizeResponse:
    """Tailor the CV to the job, check it against the original, re-score it, write the letter.

    The score is worked out again here and never taken from the client; no score locks the
    tailoring (what the CV does not hold is never added to it). If the model
    cannot give a clean answer in the attempts allowed, the answer is a ``fallback``: the original
    CV, exactly as it was sent, with a warning (``outcome.tailoring.status``).
    """
    memory = recall_decisions(user.id, body.cv, body.job, settings, analyses)
    with masked_ai_failures():
        async with usage.track("match_optimize", user.id, crm_source="web") as meter:
            optimizer = build_match_optimizer(
                settings, MeteredLLMProvider(llm, meter), embeddings, memory=memory
            )
            with time_limit(settings.match_timeout_seconds):
                result = await optimizer.optimize(
                    body.cv, body.job, company_name=body.company_name, language=body.language
                )
    response.headers["Cache-Control"] = "no-store"
    return result
