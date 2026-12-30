"""The vault: what a person chose to keep in their account, as sealed blobs.

The repository stores and finds bytes. It never opens a blob (it has no key), never reads a clock
(the caller says what "now" is) and never commits (the caller owns the unit of work).
"""

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any, cast

from sqlalchemy import CursorResult, delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConsentRequiredError
from app.db.models import CV_DATA_KINDS, User, VaultItem
from app.db.repositories.base import BaseRepository
from app.schemas.accounts import VaultItemWrite


class VaultRepository(BaseRepository[VaultItem, uuid.UUID, VaultItemWrite, VaultItemWrite]):
    """Find, put and remove the sealed items of an account."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(VaultItem, session)

    async def find(self, user_id: uuid.UUID, kind: str) -> VaultItem | None:
        """The item of this kind of this account, or ``None``."""
        statement = select(VaultItem).where(VaultItem.user_id == user_id, VaultItem.kind == kind)
        return await self._one_or_none(statement, "find")

    async def put(self, data: VaultItemWrite, *, require_consent: bool = False) -> VaultItem:
        """Add the item, or replace the one of the same kind (flushed, not committed).

        With ``require_consent`` the account is read again *in this transaction* (locked where the
        database can: ``FOR UPDATE``, so a withdrawal waits for this write) and a CV-data kind is
        refused once the explicit consent is gone: a withdrawal that commits first leaves nothing
        behind.

        Raises:
            ConsentRequiredError: The consent was taken back (nothing is written).
        """

        async def work() -> VaultItem:
            if require_consent and data.kind in CV_DATA_KINDS:
                account = (
                    await self._session.execute(
                        select(User.consent_policy_version)
                        .where(User.id == data.user_id)
                        .with_for_update()
                        .execution_options(populate_existing=True)
                    )
                ).first()
                if account is None or account[0] is None:
                    await self._session.rollback()
                    raise ConsentRequiredError("Accept the privacy policy first")
            statement = select(VaultItem).where(
                VaultItem.user_id == data.user_id, VaultItem.kind == data.kind
            )
            item = (await self._session.execute(statement)).scalars().first()
            if item is None:
                item = VaultItem(**data.model_dump())
                self._session.add(item)
            else:
                item.sealed = data.sealed
                item.due_at = data.due_at
            await self._session.flush()
            return item

        return await self._guard("put", work)

    async def remove(self, user_id: uuid.UUID, kind: str) -> bool:
        """Delete the item (flushed, not committed). ``True`` if there was one."""

        async def work() -> bool:
            result = await self._session.execute(
                delete(VaultItem).where(VaultItem.user_id == user_id, VaultItem.kind == kind)
            )
            await self._session.flush()
            return cast("CursorResult[Any]", result).rowcount > 0

        return await self._guard("remove", work)

    async def due(self, now: datetime, limit: int) -> Sequence[VaultItem]:
        """The alerts whose moment has come, the longest waiting first."""
        statement = (
            select(VaultItem)
            .where(
                VaultItem.kind == "alert", VaultItem.due_at.is_not(None), VaultItem.due_at <= now
            )
            .order_by(VaultItem.due_at)
            .limit(limit)
        )
        return await self._all(statement, "due")

    async def claim(self, user_id: uuid.UUID, now: datetime, next_due: datetime) -> bool:
        """Take an alert that is due by moving its moment ahead, in one statement.

        Two processes that both see it due cannot both take it: the database lets one UPDATE
        match. ``True`` if this call took it.
        """

        async def work() -> bool:
            result = await self._session.execute(
                update(VaultItem)
                .where(
                    VaultItem.user_id == user_id,
                    VaultItem.kind == "alert",
                    VaultItem.due_at.is_not(None),
                    VaultItem.due_at <= now,
                )
                .values(due_at=next_due)
            )
            await self._session.flush()
            return cast("CursorResult[Any]", result).rowcount == 1

        return await self._guard("claim", work)
