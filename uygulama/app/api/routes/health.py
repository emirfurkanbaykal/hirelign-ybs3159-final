"""Health check routes: liveness (``/health``) and readiness (``/health/ready``)."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app import __version__
from app.api.dependencies import get_database
from app.core.database import Database, DatabaseUnavailableError
from app.db.migrations import schema_status
from app.schemas.health import HealthResponse, ReadinessResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Liveness check")
def health() -> HealthResponse:
    """Return a basic status payload. Performs no I/O and needs no authentication."""
    return HealthResponse(status="ok", version=__version__)


@router.get("/health/ready", response_model=ReadinessResponse, summary="Readiness check")
async def ready(database: Annotated[Database, Depends(get_database)]) -> ReadinessResponse:
    """Say whether the database answers and the migrations are applied (503 if not).

    It answers with a status only: no address, no driver, no version of the schema.
    """
    await database.check()
    status = await schema_status(database)
    if status != "current":
        raise DatabaseUnavailableError(
            "The database schema is not up to date; apply the migrations (alembic upgrade head)",
            code="database_schema_outdated",
        )
    return ReadinessResponse(status="ready", database="ok", schema_version="current")
