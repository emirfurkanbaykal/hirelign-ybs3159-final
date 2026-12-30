"""Job search route: a discovery list (up to 15) of postings, each with its link and a quick label.

An orchestrator, like the match routes: it holds no rule of its own (the search, the link check and
the scoring are in ``app.services.jobs``). Nothing is stored: the CV lives in the request. Only its
job titles and skills leave the server, as a search, and the answer says which words were searched.
No listing is analysed here (no parsing, no embeddings, no judge): each gets a three-step
compatibility label made in the process. The exact score comes
from the match step or the browser extension. The call is still counted as ``match_analyze``.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response

from app.api.dependencies import (
    ConsentedUserDep,
    PostingCacheDep,
    get_app_settings,
    get_embedding_provider,
    get_http_client,
    get_llm_provider,
    get_usage_service,
    get_vault_service,
)
from app.api.guards import masked_ai_failures, time_limit
from app.api.quota import require_quota
from app.core.config import Settings
from app.core.embeddings import EmbeddingProvider
from app.core.llm import ILLMProvider
from app.core.vault import VaultError
from app.schemas.error import ErrorResponse
from app.schemas.jobs import JobSearchRequest, JobSearchResponse
from app.services.jobs import HttpClient, build_job_search
from app.services.llm.metered import MeteredLLMProvider
from app.services.usage import UsageService
from app.services.vault import VaultService

router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])

_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    422: {"model": ErrorResponse, "description": "The CV has no job title or skill to search with"},
    429: {"model": ErrorResponse, "description": "The month's quota is used up (`quota_exceeded`)"},
    500: {"model": ErrorResponse, "description": "A fault of this installation (a missing key)"},
    503: {"model": ErrorResponse, "description": "The job source or the AI service is unavailable"},
}


@router.post(
    "/search",
    response_model=JobSearchResponse,
    summary="Discover job listings that fit a CV (up to 15, with a compatibility label)",
    responses=_ERRORS,
    dependencies=[Depends(require_quota)],
)
async def search_jobs(
    body: JobSearchRequest,
    response: Response,
    user: ConsentedUserDep,
    settings: Annotated[Settings, Depends(get_app_settings)],
    llm: Annotated[ILLMProvider, Depends(get_llm_provider)],
    embeddings: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
    usage: Annotated[UsageService, Depends(get_usage_service)],
    http: Annotated[HttpClient, Depends(get_http_client)],
    postings: PostingCacheDep,
    vault: Annotated[VaultService, Depends(get_vault_service)],
) -> JobSearchResponse:
    """Search with the titles and skills of the CV, drop dead links, label each listing.

    ``compatibility_label`` is a quick hint (``Çok Uyumlu`` / ``Orta Uyumlu`` / ``Az Uyumlu``, or
    ``Düşük İlgi`` when there was too little to go on); ``score`` is null. Fewer than five
    listings are widened once with older postings from LinkedIn's public search.
    The exact score comes from the match step or the extension.
    """
    try:  # a posting the person hid is neither searched for again nor scored (it costs)
        saved = await vault.saved_jobs(user.id)
        hidden = frozenset(job.url for job in saved.jobs if job.status == "hidden")
    except VaultError:
        hidden = frozenset()
    with masked_ai_failures():
        async with usage.track("match_analyze", user.id) as meter:
            service = build_job_search(
                settings,
                MeteredLLMProvider(llm, meter),
                embeddings,
                http,
                posting_cache=postings,
                meter=meter,
            )
            with time_limit(settings.match_timeout_seconds):
                result = await service.search(body, skip_urls=hidden)
    response.headers["Cache-Control"] = "no-store"  # it is a person's CV
    return result
