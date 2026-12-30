"""The repositories: the only code that talks to the database for a table."""

from app.db.repositories.api_keys import ApiKeyRepository
from app.db.repositories.base import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, BaseRepository
from app.db.repositories.crm_outbox import CrmOutboxRepository
from app.db.repositories.usage_logs import TokenTotals, UsageLogRepository
from app.db.repositories.users import UserRepository
from app.db.repositories.vault import VaultRepository

__all__ = [
    "DEFAULT_PAGE_SIZE",
    "MAX_PAGE_SIZE",
    "ApiKeyRepository",
    "BaseRepository",
    "CrmOutboxRepository",
    "TokenTotals",
    "UsageLogRepository",
    "UserRepository",
    "VaultRepository",
]
