"""FastAPI application entry point.

Run with: ``uvicorn app.main:app --reload``
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.router import api_router
from app.core.body_limit import BodyLimitMiddleware
from app.core.config import Settings, get_settings
from app.core.database import Database, DatabaseUnavailableError
from app.core.errors import register_exception_handlers
from app.core.logging_config import configure_logging
from app.core.request_id import RequestIdMiddleware
from app.db.migrations import schema_status
from app.services.alerts import AlertRuntime, alert_loop
from app.services.auth import build_auth_components
from app.services.crm.client import UrllibCrmTransport
from app.services.crm.sender import CrmSender, crm_loop
from app.services.embeddings import build_embedding_provider
from app.services.jobs import UrllibClient
from app.services.llm import build_llm_provider
from app.services.mail import build_mailer
from app.web import mount_site, mount_web

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the FastAPI application.

    Args:
        settings: Optional settings override (used by tests). When omitted, the
            settings are loaded from the environment and validated, so a missing
            required variable stops startup here.
    """
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    if settings.environment != "production" and not settings.llm_zdr_confirmed:
        logger.warning(
            "LLM_ZDR_CONFIRMED is not set: use synthetic data only and do not send "
            "real user CVs to the LLM provider."
        )

    if settings.auth_secret_is_ephemeral:
        logger.warning(
            "auth_secret_ephemeral: no AUTH_SECRET_KEY is set, so a key was made for this "
            "process: access tokens stop working when it restarts (required in production)"
        )

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        """Connect to the database at startup (fail fast), close its connections at shutdown."""
        database = Database(settings)
        try:
            await database.check()
            status = await schema_status(database)
        except DatabaseUnavailableError:
            await database.dispose()
            raise  # the application does not start without its database
        logger.info("database_connected database=%s schema=%s", database.describe(), status)
        if status != "current":
            logger.warning(
                "database_schema_%s: apply the migrations (alembic upgrade head)", status
            )
        application.state.database = database
        night: asyncio.Task[None] | None = None
        if settings.alerts_scheduler_enabled:
            if settings.vault_key is None:
                logger.warning("alerts_scheduler_off: ALERTS_SCHEDULER_ENABLED needs a VAULT_KEY")
            else:
                runtime = AlertRuntime(
                    database=database,
                    settings=settings,
                    llm=build_llm_provider(settings),
                    embeddings=build_embedding_provider(settings),
                    http=UrllibClient(),
                    mailer=build_mailer(settings),
                )
                night = asyncio.create_task(alert_loop(runtime))
                logger.info("alerts_scheduler_on every=hour mail=%s", runtime.mailer is not None)
        crm_task: asyncio.Task[None] | None = None
        if settings.crm_enabled and settings.crm_base_url and settings.engine_key:
            sender = CrmSender(
                database,
                settings,
                UrllibCrmTransport(
                    settings.crm_base_url, settings.engine_key, settings.crm_timeout_seconds
                ),
            )
            crm_task = asyncio.create_task(crm_loop(sender, settings.crm_poll_seconds))
            logger.info("crm_sender_on every=%ss", settings.crm_poll_seconds)
        else:
            missing = [
                name
                for name, value in (
                    ("crm_base_url", settings.crm_base_url),
                    ("engine_key", settings.engine_key),
                    ("vault_key", settings.vault_key),
                )
                if not value
            ]
            logger.info("crm_off reason=missing_%s", "+".join(missing) or "setting")
        try:
            yield
        finally:
            if night is not None:
                night.cancel()
            if crm_task is not None:
                crm_task.cancel()
            await database.dispose()
            logger.info("database_closed database=%s", database.describe())

    application = FastAPI(
        title=settings.app_name,
        version=__version__,
        debug=settings.debug,
        lifespan=lifespan,
    )
    application.state.settings = settings
    application.state.auth = build_auth_components(settings)  # shared by every request

    # The Streamlit frontend runs on a different origin/port, so cross-origin
    # requests are allowed only from the explicitly configured origins.
    # The body limit stands inside CORS (so its 413 carries the CORS headers) and inside the request
    # id middleware. The CV upload has a limit of its own (the size of a PDF, ``MAX_PDF_SIZE_MB``).
    application.add_middleware(
        BodyLimitMiddleware,
        max_bytes=settings.max_request_body_kb * 1024,
        exempt_paths={"/api/v1/cv/parse"},
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    # Added last, so it is the outermost middleware and every response carries a request id.
    application.add_middleware(RequestIdMiddleware)
    register_exception_handlers(application)

    application.include_router(api_router)
    if settings.web_enabled:
        mount_web(application)  # last: the API routes above keep their paths
        mount_site(application)  # the promotional site, at /
    return application


app = create_app()
