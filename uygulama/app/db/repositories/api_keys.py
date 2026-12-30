"""API keys (stored by their hash)."""

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ApiKey
from app.db.repositories.base import BaseRepository
from app.schemas.accounts import ApiKeyCreate, ApiKeyUpdate


class ApiKeyRepository(BaseRepository[ApiKey, uuid.UUID, ApiKeyCreate, ApiKeyUpdate]):
    """Find and store API keys. Whether a key is still valid is a rule for a service."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(ApiKey, session)

    async def get_by_hash(self, key_hash: str) -> ApiKey | None:
        """The key with this SHA-256 hash, or ``None``."""
        statement = select(ApiKey).where(ApiKey.key_hash == key_hash)
        return await self._one_or_none(statement, "get_by_hash")

    async def list_for_user(self, user_id: uuid.UUID) -> Sequence[ApiKey]:
        """The keys of an account, oldest first."""
        statement = (
            select(ApiKey).where(ApiKey.user_id == user_id).order_by(ApiKey.created_at, ApiKey.id)
        )
        return await self._all(statement, "list_for_user")
