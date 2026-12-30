"""``POST /api/v1/match/optimize-saved``: the saved CV tailored to a saved posting.

Both are read from the vault by the id of the posting: the client sends no CV, no score and no
requirements. ``match.py`` keeps working on what it is sent and never opens the vault.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response

from app.api.dependencies import (
    AnalysisCacheDep,
    ConsentedUserDep,
    get_app_settings,
    get_embedding_provider,
    get_llm_provider,
    get_usage_service,
    get_vault_service,
)
from app.api.guards import masked_ai_failures, time_limit
from app.api.quota import require_quota
from app.core.config import Settings
from app.core.embeddings import EmbeddingProvider
from app.core.llm import ILLMProvider
from app.core.vault import PostingMissingError
from app.schemas.error import ErrorResponse
from app.schemas.match import OptimizeResponse, OptimizeSavedRequest
from app.services.llm.metered import MeteredLLMProvider
from app.services.match.decisions import recall_decisions
from app.services.match.factory import build_match_optimizer
from app.services.usage import UsageService
from app.services.vault import VaultService

router = APIRouter(prefix="/api/v1/match", tags=["match"])

MAX_COMPANY_CHARS = 120  # the bound of ``OptimizeRequest.company_name``

_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    403: {"model": ErrorResponse, "description": "The explicit consent has not been given"},
    404: {
        "model": ErrorResponse,
        "description": "No saved CV (`saved_cv_not_found`) or no such saved posting "
        "(`saved_job_not_found`)",
    },
    409: {
        "model": ErrorResponse,
        "description": "The posting was saved without its requirements (`posting_missing`)",
    },
    429: {"model": ErrorResponse, "description": "The month's quota is used up"},
    503: {"model": ErrorResponse, "description": "The AI service or the vault is unavailable"},
}


@router.post(
    "/optimize-saved",
    response_model=OptimizeResponse,
    summary="Tailor my saved CV to a posting I saved",
    responses=_ERRORS,
    dependencies=[Depends(require_quota)],
)
async def optimize_saved(
    body: OptimizeSavedRequest,
    response: Response,
    user: ConsentedUserDep,
    settings: Annotated[Settings, Depends(get_app_settings)],
    llm: Annotated[ILLMProvider, Depends(get_llm_provider)],
    embeddings: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
    usage: Annotated[UsageService, Depends(get_usage_service)],
    vault: Annotated[VaultService, Depends(get_vault_service)],
    analyses: AnalysisCacheDep,
) -> OptimizeResponse:
    """The same chain as ``/optimize``. What is missing (404, 409) is told before any model call."""
    cv = await vault.load_cv(user.id)
    job = await vault.load_job(user.id, body.job_id)
    if job.posting is None:
        raise PostingMissingError("The saved posting has no requirements. Analyze it first.")
    company = (job.company or "")[:MAX_COMPANY_CHARS].strip() or None
    memory = recall_decisions(user.id, cv, job.posting, settings, analyses, saved=job.decisions)
    with masked_ai_failures():
        async with usage.track("match_optimize", user.id, crm_source="web") as meter:
            optimizer = build_match_optimizer(
                settings, MeteredLLMProvider(llm, meter), embeddings, memory=memory
            )
            with time_limit(settings.match_timeout_seconds):
                result = await optimizer.optimize(
                    cv, job.posting, company_name=company, language=body.language
                )
    response.headers["Cache-Control"] = "no-store"
    return result
