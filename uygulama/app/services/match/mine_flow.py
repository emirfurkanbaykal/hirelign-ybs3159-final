"""The whole of analyze-mine for one request, after the route has said who is asking (F2).

Order (E15, E50 to E52): the length of the text, the rate limit, the quota, the saved CV, the
memory of analyses, then the analysis inside the usage record. The CV is the whole saved CV and
the posting text keeps its lines, so the score is the one ``/match/analyze`` gives: the group's
formula, no model scores. The posting text, the CV and ``source_domain`` are neither stored nor
logged here (this package logs nothing).
"""

import math
from dataclasses import dataclass

from app.core.config import Settings
from app.core.embeddings import EmbeddingProvider
from app.core.exceptions import RateLimitedError, ValidationAppError
from app.core.llm import ILLMProvider
from app.core.ratelimit import WindowLimits
from app.schemas.auth import CurrentUser
from app.schemas.mine import AnalyzeMineRequest, AnalyzeMineResponse
from app.services.crm.events import crm_source, summarize
from app.services.evidence.approval import bank_version
from app.services.evidence.bank import bank_rows
from app.services.job_posting import ReadingCache
from app.services.judge.memory import DecisionMemory
from app.services.llm.metered import MeteredLLMProvider
from app.services.match.analysis_cache import AnalysisCache, analysis_key
from app.services.match.decisions import decisions_basis
from app.services.match.domain import registrable_domain
from app.services.match.factory import build_match_analyzer
from app.services.match.mine import build_mine_response
from app.services.skills.practice import practice_lines
from app.services.usage import UsageService
from app.services.usage.flights import UserFlights as UserFlights
from app.services.usage.quota import ensure_quota
from app.services.vault import VaultService


@dataclass(frozen=True, slots=True)
class MineParts:
    """What one analyze-mine call needs besides the request and the person."""

    settings: Settings
    llm: ILLMProvider
    embeddings: EmbeddingProvider
    usage: UsageService
    vault: VaultService
    limits: WindowLimits
    flights: UserFlights
    postings: ReadingCache | None
    analyses: AnalysisCache | None


def squeezed(text: str) -> str:
    """The text with every run of white space made one space (what the length is measured on)."""
    return " ".join(text.split())


def tidy_lines(text: str) -> str:
    """The text with its lines kept, blanks inside a line made one and empty lines dropped.

    A page read by the extension is full of layout blanks: they never count for the length limit
    of the reader, and the section headings still stand on lines of their own.
    """
    lines = (" ".join(line.split()) for line in text.splitlines())
    return "\n".join(line for line in lines if line)


async def analyze_mine(
    user: CurrentUser, body: AnalyzeMineRequest, parts: MineParts
) -> AnalyzeMineResponse:
    """Score the saved CV of ``user`` against the posting text.

    Raises:
        ValidationAppError: The text is shorter than ``ANALYZE_MINE_MIN_CHARS`` (422).
        RateLimitedError: Too many requests (429, ``Retry-After``). A memory hit counts too.
        QuotaExceededError: The month's tokens are used up (429).
        SavedCvNotFoundError: No saved CV (404). It is read from the vault, never sent.
    """
    settings = parts.settings
    text = tidy_lines(body.job_text)  # its lines stay: the section headings are read from them
    if len(squeezed(text)) < settings.analyze_mine_min_chars:
        raise ValidationAppError("The posting text is too short.")
    registrable_domain(body.source_domain)  # checked and reduced; it is not kept anywhere
    wait = parts.limits.hit(str(user.id))
    if wait is not None:
        raise RateLimitedError(math.ceil(wait))
    async with parts.flights.hold(str(user.id)):
        return await _analyze_alone(user, body, parts, text)


async def _analyze_alone(
    user: CurrentUser, body: AnalyzeMineRequest, parts: MineParts, text: str
) -> AnalyzeMineResponse:
    """The rest, with nobody else of the same person asking at the same time."""
    settings = parts.settings
    await ensure_quota(user.id, parts.usage)
    cv = await parts.vault.load_cv(user.id)
    version = bank_version(cv)
    key = analysis_key(
        user_id=str(user.id),
        evidence_version=version,
        job_text=text,
        language=body.language,
        settings=settings,
    )
    # "" = an event without a source (an address says nothing): the call still counts for the CRM.
    source = crm_source(body.source_domain) or ""
    async with parts.usage.track("match_analyze", user.id, crm_source=source) as meter:
        cached = parts.analyses.get(key) if parts.analyses is not None else None
        if cached is not None:
            meter.crm_summary = summarize(cached)
            return cached
        memory = DecisionMemory()
        analyzer = build_match_analyzer(
            settings,
            MeteredLLMProvider(parts.llm, meter),
            parts.embeddings,
            posting_cache=parts.postings,
            memory=memory,
        )
        job, scored = await analyzer.analyze_scored(cv, text, language=body.language)
        result = build_mine_response(
            scored,
            bank_rows(cv),
            title=job.job_title,
            posting=job,
            evidence_version=version,
            floor=settings.partial_credit_floor,
            threshold=settings.semantic_match_threshold,
            locked=settings.locked_threshold,
            approved=settings.approved_threshold,
            written=practice_lines(cv),
        )
        meter.crm_summary = summarize(result)
        if parts.analyses is not None:
            # Kept with the posting if the person saves it: the tailoring starts from this score.
            decided = memory.keep(cv_version=version, basis=decisions_basis(job, settings))
            parts.analyses.put(key, result, user_id=str(user.id), decisions=decided)
        return result
