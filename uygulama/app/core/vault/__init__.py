"""The vault's errors (the contract with the API layer). No storage code here."""

from app.core.vault.base import (
    AlertHoursError,
    AlertLimitReachedError,
    AlertNeedsEmailError,
    AlertNotFoundError,
    MailNotConfiguredError,
    PostingMissingError,
    SavedCvNotFoundError,
    SavedJobNotFoundError,
    VaultError,
    VaultNotConfiguredError,
    VaultUnreadableError,
)

__all__ = [
    "AlertHoursError",
    "AlertLimitReachedError",
    "AlertNeedsEmailError",
    "AlertNotFoundError",
    "MailNotConfiguredError",
    "PostingMissingError",
    "SavedCvNotFoundError",
    "SavedJobNotFoundError",
    "VaultError",
    "VaultNotConfiguredError",
    "VaultUnreadableError",
]
