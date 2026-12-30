"""Dependencies shared by the routes: the database, and the services built on the repositories.

Routes ask for a *service*; a service is given its repositories; the repositories are given the
session of the request. The routes and the services import no SQLAlchemy: the session never leaves
``app.db``.
"""

import logging
import threading
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import OAuth2PasswordBearer

from app.core.config import Settings
from app.core.embeddings import EmbeddingProvider
from app.core.exceptions import ConsentRequiredError, NotAuthenticatedError
from app.core.llm import ILLMProvider
from app.core.pdf import PdfTextExtractor
from app.core.ratelimit import WindowLimits
from app.core.rendering import CVPdfRenderer
from app.db.dependencies import (
    get_api_key_repository,
    get_crm_outbox_repository,
    get_database,
    get_session,
    get_usage_log_repository,
    get_user_repository,
    get_vault_repository,
)
from app.db.repositories import (
    ApiKeyRepository,
    CrmOutboxRepository,
    UsageLogRepository,
    UserRepository,
    VaultRepository,
)
from app.schemas.auth import CurrentUser
from app.services.accounts import AccountExporter, AccountService
from app.services.auth import AuthComponents, AuthService
from app.services.crm.outbox import CrmOutboxWriter
from app.services.embeddings import build_embedding_provider
from app.services.identity import GoogleVerifier, IdentityService, Limits
from app.services.job_posting import ReadingCache, build_reading_cache
from app.services.jobs import HttpClient, UrllibClient
from app.services.llm import build_llm_provider
from app.services.mail import Mailer, build_mailer
from app.services.match.analysis_cache import AnalysisCache, build_analysis_cache
from app.services.pdf import build_pdf_extractor
from app.services.rendering import build_pdf_renderer
from app.services.usage import UsageService
from app.services.usage.flights import UserFlights
from app.services.vault import Sealer, VaultService

logger = logging.getLogger(__name__)

__all__ = [
    "ConsentedUserDep",
    "CurrentUserDep",
    "get_account_service",
    "get_api_key_repository",
    "get_auth_service",
    "get_consented_user",
    "get_current_user",
    "get_google_verifier",
    "get_identity_service",
    "get_limits",
    "get_llm_provider",
    "get_mailer",
    "get_outbox_writer",
    "get_pdf_extractor",
    "get_pdf_renderer",
    "get_app_settings",
    "get_database",
    "get_embedding_provider",
    "get_http_client",
    "get_session",
    "get_usage_log_repository",
    "get_usage_service",
    "get_user_repository",
    "get_vault_service",
]


def get_app_settings(request: Request) -> Settings:
    """The settings the application was built with (see ``create_app``)."""
    settings = getattr(request.app.state, "settings", None)
    if not isinstance(settings, Settings):
        raise RuntimeError("the application has no settings: build it with create_app")
    return settings


def get_outbox_writer(
    outbox: Annotated[CrmOutboxRepository, Depends(get_crm_outbox_repository)],
    users: Annotated[UserRepository, Depends(get_user_repository)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> CrmOutboxWriter | None:
    """The CRM outbox writer of this request's session, or ``None`` without a vault key.

    With the CRM off the writer only keeps the erasure (it is never asked for other rows)."""
    if settings.vault_key is None:
        return None
    return CrmOutboxWriter(
        outbox,
        users,
        Sealer(settings.vault_key.get_secret_value()),
        policy_version=settings.privacy_policy_version,
        send_occurred_at=settings.crm_send_occurred_at,
        enabled=settings.crm_enabled,
    )


def get_usage_service(
    usage: Annotated[UsageLogRepository, Depends(get_usage_log_repository)],
    users: Annotated[UserRepository, Depends(get_user_repository)],
    writer: Annotated[CrmOutboxWriter | None, Depends(get_outbox_writer)],
) -> UsageService:
    """The usage service, with the repositories of this request (and so its session)."""
    return UsageService(usage, users, outbox=writer)


def get_account_service(
    users: Annotated[UserRepository, Depends(get_user_repository)],
    writer: Annotated[CrmOutboxWriter | None, Depends(get_outbox_writer)],
) -> AccountService:
    """The account service, with the repository (and so the session) of this request."""
    return AccountService(users, outbox=writer)


# --- authentication -----------------------------------------------------------------

# Reads "Authorization: Bearer <token>". ``auto_error=False``: a missing header is answered by
# our own error (the standard body, and the WWW-Authenticate header a 401 needs), not the library's.
oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/v1/auth/login",
    auto_error=False,
    description="Log in at /api/v1/auth/login, then send `Authorization: Bearer <token>`.",
)


def get_auth_components(request: Request) -> AuthComponents:
    """The hasher and the token maker of the application (made once, in ``create_app``)."""
    components = getattr(request.app.state, "auth", None)
    if not isinstance(components, AuthComponents):
        raise RuntimeError("authentication is not set up: build the app with create_app")
    return components


def get_auth_service(
    users: Annotated[UserRepository, Depends(get_user_repository)],
    components: Annotated[AuthComponents, Depends(get_auth_components)],
    writer: Annotated[CrmOutboxWriter | None, Depends(get_outbox_writer)],
) -> AuthService:
    """The authentication service, with the repository (and so the session) of this request."""
    return AuthService(
        users,
        components.hasher,
        components.tokens,
        policy_version=components.policy_version,
        registration_enabled=components.registration_enabled,
        login_key=components.login_key,
        outbox=writer,
    )


def bearer_token(token: Annotated[str | None, Depends(oauth2_scheme)]) -> str:
    """The token of the request, or a 401 at once (before any database is asked)."""
    if not token:
        logger.warning("auth_token_rejected reason=no_token")
        raise NotAuthenticatedError
    return token


async def get_current_user(
    request: Request,
    token: Annotated[str, Depends(bearer_token)],
    auth: Annotated[AuthService, Depends(get_auth_service)],
) -> CurrentUser:
    """Who is asking: the account of a valid token, or a 401. Put it on every protected route.

    The parameters are resolved in this order, so a request without a token is refused before the
    database is even touched. The user is also put on ``request.state.user`` for what runs after.
    """
    user = await auth.resolve_token(token)
    request.state.user = user
    return user


CurrentUserDep = Annotated[CurrentUser, Depends(get_current_user)]


async def get_consented_user(user: CurrentUserDep) -> CurrentUser:
    """Who is asking, if they have accepted the privacy policy that is in force; else a 403.

    Put it on every route that processes a candidate's CV or what is made of it. It is *not* on the
    routes a user must always reach: who am I, the consent itself, their usage, and the erasure of
    their account (the right to be forgotten must not wait for a consent).

    Raises:
        ConsentRequiredError: No consent on record, or one to an older version (403).
    """
    if user.consent_required:
        logger.warning("consent_required user_id=%s", user.id)
        raise ConsentRequiredError(
            "Accept the current privacy policy first (PUT /api/v1/consent/me)"
        )
    return user


ConsentedUserDep = Annotated[CurrentUser, Depends(get_consented_user)]


# --- what a route that reads a CV needs ---------------------------------------------


def get_mailer(settings: Annotated[Settings, Depends(get_app_settings)]) -> Mailer | None:
    """The e-mail sender, or ``None`` when this installation has none set up."""
    return build_mailer(settings)


def get_limits(
    request: Request, settings: Annotated[Settings, Depends(get_app_settings)]
) -> Limits:
    """The counters of the open routes (one set for the process)."""
    limits: Limits | None = getattr(request.app.state, "limits", None)
    if limits is None:
        limits = Limits(
            settings.login_attempts_per_15min, settings.signups_per_hour, settings.mails_per_hour
        )
        request.app.state.limits = limits
    return limits


def get_google_verifier(
    request: Request, settings: Annotated[Settings, Depends(get_app_settings)]
) -> GoogleVerifier | None:
    """The Google token checker, or ``None`` when no Client ID is set."""
    if not settings.google_client_id:
        return None
    verifier: GoogleVerifier | None = getattr(request.app.state, "google", None)
    if verifier is None:
        verifier = GoogleVerifier(settings.google_client_id)
        request.app.state.google = verifier
    return verifier


def get_vault_service(
    items: Annotated[VaultRepository, Depends(get_vault_repository)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> VaultService:
    """The vault of this request: sealed with the key of the settings (none: it is switched off)."""
    key = settings.vault_key.get_secret_value() if settings.vault_key else None
    return VaultService(items, Sealer(key) if key else None, require_consent=True)


def get_account_exporter(
    users: Annotated[UserRepository, Depends(get_user_repository)],
    api_keys: Annotated[ApiKeyRepository, Depends(get_api_key_repository)],
    usage: Annotated[UsageLogRepository, Depends(get_usage_log_repository)],
    vault: Annotated[VaultService, Depends(get_vault_service)],
) -> AccountExporter:
    """The copy of an account's data, with the repositories (and so the session) of this request."""
    return AccountExporter(users, api_keys, usage, vault)


def get_pdf_extractor(
    request: Request, settings: Annotated[Settings, Depends(get_app_settings)]
) -> PdfTextExtractor:
    """The PDF reader (stateless: made once, on first use)."""
    extractor = getattr(request.app.state, "pdf_extractor", None)
    if extractor is None:
        extractor = build_pdf_extractor(settings)
        request.app.state.pdf_extractor = extractor
    return extractor


def get_pdf_renderer(
    request: Request, settings: Annotated[Settings, Depends(get_app_settings)]
) -> CVPdfRenderer:
    """The CV-to-PDF renderer (made once, on first use: it owns the limit on simultaneous PDFs)."""
    renderer = getattr(request.app.state, "pdf_renderer", None)
    if renderer is None:
        renderer = build_pdf_renderer(settings)
        request.app.state.pdf_renderer = renderer
    return renderer


def get_posting_cache(
    request: Request, settings: Annotated[Settings, Depends(get_app_settings)]
) -> ReadingCache | None:
    """How posting texts were read (made on first use, then shared by the requests of the process).

    It holds what a posting states, never a CV, and only in memory: see
    :mod:`app.services.job_posting.cache`. ``None`` when ``JOB_POSTING_CACHE_ENTRIES`` is 0.
    """
    if settings.job_posting_cache_entries == 0:
        return None
    cache: ReadingCache | None = getattr(request.app.state, "posting_cache", None)
    if cache is None:
        cache = build_reading_cache(settings)
        request.app.state.posting_cache = cache
    return cache


PostingCacheDep = Annotated[ReadingCache | None, Depends(get_posting_cache)]


_ANALYSIS_CACHE_LOCK = threading.Lock()


def get_analysis_cache(
    request: Request, settings: Annotated[Settings, Depends(get_app_settings)]
) -> AnalysisCache | None:
    """Whole analyses (made on first use, then shared); ``None`` when the entries setting is 0."""
    if settings.analysis_cache_entries == 0:
        return None
    with _ANALYSIS_CACHE_LOCK:  # two first requests must not make two caches
        cache: AnalysisCache | None = getattr(request.app.state, "analysis_cache", None)
        if cache is None:
            cache = build_analysis_cache(settings)
            request.app.state.analysis_cache = cache
        return cache


AnalysisCacheDep = Annotated[AnalysisCache | None, Depends(get_analysis_cache)]


_MINE_LIMITS_LOCK = threading.Lock()


def get_mine_limits(
    request: Request, settings: Annotated[Settings, Depends(get_app_settings)]
) -> WindowLimits:
    """The counters of analyze-mine, per person (made on first use, one set for the process)."""
    with _MINE_LIMITS_LOCK:
        limits: WindowLimits | None = getattr(request.app.state, "mine_limits", None)
        if limits is None:
            limits = WindowLimits(
                (
                    (settings.analyze_mine_per_minute, 60.0),
                    (settings.analyze_mine_per_hour, 3600.0),
                )
            )
            request.app.state.mine_limits = limits
        return limits


CONTACT_PER_MINUTE = 5  # messages of one address; the CRM's own limit is shared by all visitors


def get_contact_limits(request: Request) -> WindowLimits:
    """The counters of the site's contact form, per address (one set for the process)."""
    with _MINE_LIMITS_LOCK:
        limits: WindowLimits | None = getattr(request.app.state, "contact_limits", None)
        if limits is None:
            limits = WindowLimits(((CONTACT_PER_MINUTE, 60.0),))
            request.app.state.contact_limits = limits
        return limits


def get_mine_flights(request: Request) -> UserFlights:
    """One analysis at a time for each person (one set for the process)."""
    with _MINE_LIMITS_LOCK:
        flights: UserFlights | None = getattr(request.app.state, "mine_flights", None)
        if flights is None:
            flights = UserFlights()
            request.app.state.mine_flights = flights
        return flights


def get_llm_provider(
    request: Request, settings: Annotated[Settings, Depends(get_app_settings)]
) -> ILLMProvider:
    """The LLM provider (made on first use, then shared: it keeps a connection pool).

    Raises:
        LLMConfigurationError: There is no API key. Said on the first request that needs one, not
            at start-up: an installation that does not parse CVs needs none.
    """
    provider = getattr(request.app.state, "llm_provider", None)
    if provider is None:
        provider = build_llm_provider(settings)
        request.app.state.llm_provider = provider
    return provider


def get_embedding_provider(
    request: Request, settings: Annotated[Settings, Depends(get_app_settings)]
) -> EmbeddingProvider:
    """The embedding provider (made on first use, then shared: it keeps a connection pool).

    Only the client is shared; what is embedded is not remembered between requests (each request
    builds its own cache).

    Raises:
        LLMConfigurationError: There is no API key (said on the first request that needs one).
    """
    provider = getattr(request.app.state, "embedding_provider", None)
    if provider is None:
        provider = build_embedding_provider(settings)
        request.app.state.embedding_provider = provider
    return provider


def get_http_client(request: Request) -> HttpClient:
    """The client for outgoing requests of the job search (one for the process; it keeps no state).

    The tests replace it (``app.dependency_overrides``), so no test reaches the internet.
    """
    client: HttpClient | None = getattr(request.app.state, "http_client", None)
    if client is None:
        client = UrllibClient()
        request.app.state.http_client = client
    return client


def get_identity_service(
    users: Annotated[UserRepository, Depends(get_user_repository)],
    vault: Annotated[VaultService, Depends(get_vault_service)],
    auth: Annotated[AuthService, Depends(get_auth_service)],
    components: Annotated[AuthComponents, Depends(get_auth_components)],
    mailer: Annotated[Mailer | None, Depends(get_mailer)],
    limits: Annotated[Limits, Depends(get_limits)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    google: Annotated[GoogleVerifier | None, Depends(get_google_verifier)],
) -> IdentityService:
    """Accounts with an e-mail address or Google, on the session of this request."""
    return IdentityService(
        users,
        vault,
        auth,
        components.hasher,
        mailer,
        limits,
        secret=settings.jwt_secret.get_secret_value(),
        key=components.login_key,
        base_url=settings.public_base_url,
        enabled=settings.email_signup_enabled,
        google=google,
    )
