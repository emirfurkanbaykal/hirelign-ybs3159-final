"""``POST /api/v1/match/analyze-mine``: the saved CV against the posting the candidate opened.

An orchestrator like ``match.py``: the rules are in ``app.services.match.mine_flow``. The CV is
read from the vault (the whole saved CV), never sent. ``source_domain`` is checked and then not
used: it is neither stored nor logged (F5 keeps it for the outbox).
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
    get_mine_flights,
    get_mine_limits,
    get_usage_service,
    get_vault_service,
)
from app.api.guards import masked_ai_failures, time_limit
from app.core.config import Settings
from app.core.embeddings import EmbeddingProvider
from app.core.llm import ILLMProvider
from app.core.ratelimit import WindowLimits
from app.schemas.error import ErrorResponse
from app.schemas.mine import AnalyzeMineRequest, AnalyzeMineResponse
from app.services.match.mine_flow import MineParts, analyze_mine
from app.services.usage import UsageService
from app.services.usage.flights import UserFlights
from app.services.vault import VaultService

router = APIRouter(prefix="/api/v1/match", tags=["match"])

_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    403: {"model": ErrorResponse, "description": "The explicit consent has not been given"},
    404: {"model": ErrorResponse, "description": "No saved CV (`saved_cv_not_found`)"},
    422: {"model": ErrorResponse, "description": "The text cannot be used"},
    429: {
        "model": ErrorResponse,
        "description": "Too many requests (`rate_limited`, with `Retry-After`) or the month's "
        "quota is used up (`quota_exceeded`)",
    },
    500: {"model": ErrorResponse, "description": "An error of this installation"},
    503: {"model": ErrorResponse, "description": "The AI service or the vault is unavailable"},
}


@router.post(
    "/analyze-mine",
    response_model=AnalyzeMineResponse,
    summary="Score the candidate's saved CV against a job posting text",
    responses=_ERRORS,
)
async def analyze_mine_route(
    body: AnalyzeMineRequest,
    response: Response,
    user: ConsentedUserDep,
    settings: Annotated[Settings, Depends(get_app_settings)],
    llm: Annotated[ILLMProvider, Depends(get_llm_provider)],
    embeddings: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
    usage: Annotated[UsageService, Depends(get_usage_service)],
    vault: Annotated[VaultService, Depends(get_vault_service)],
    limits: Annotated[WindowLimits, Depends(get_mine_limits)],
    flights: Annotated[UserFlights, Depends(get_mine_flights)],
    postings: PostingCacheDep,
    analyses: AnalysisCacheDep,
) -> AnalyzeMineResponse:
    """Order: consent, rate limit, quota, the CV, the memory, the analysis."""
    parts = MineParts(settings, llm, embeddings, usage, vault, limits, flights, postings, analyses)
    with masked_ai_failures(), time_limit(settings.match_timeout_seconds):
        result = await analyze_mine(user, body, parts)
    response.headers["Cache-Control"] = "no-store"  # it is a person's CV
    return result
