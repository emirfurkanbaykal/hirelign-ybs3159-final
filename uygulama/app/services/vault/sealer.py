"""Sealing: what a person chose to keep is encrypted before it reaches the database.

Fernet (AES-128-CBC with an HMAC, from the ``cryptography`` library). The key lives in the settings,
never in the database, so a copy of the database alone shows nothing. This is encryption at rest
with a key the operator holds: it protects a leaked database or backup, not a malicious operator.
"""

from cryptography.fernet import Fernet, InvalidToken

from app.core.vault import VaultNotConfiguredError, VaultUnreadableError


class Sealer:
    """Seal and open bytes with one key."""

    def __init__(self, key: str) -> None:
        try:
            self._fernet = Fernet(key.encode())
        except (ValueError, TypeError):
            raise VaultNotConfiguredError("The vault key is not a valid Fernet key.") from None

    def seal(self, data: bytes) -> bytes:
        return self._fernet.encrypt(data)

    def unseal(self, token: bytes) -> bytes:
        try:
            return self._fernet.decrypt(token)
        except InvalidToken:
            raise VaultUnreadableError("A saved item could not be opened.") from None
