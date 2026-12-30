"""Schemas for the health endpoints."""

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Basic liveness information. Contains no environment or secret details."""

    status: Literal["ok"]
    version: str


class ReadinessResponse(BaseModel):
    """Whether the application can do its work: its database answers and its schema is current."""

    status: Literal["ready"]
    database: Literal["ok"]
    schema_version: Literal["current"]
