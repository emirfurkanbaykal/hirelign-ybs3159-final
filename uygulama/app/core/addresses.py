"""E-mail addresses: tidy, check, and the hash an account is found by (never the address itself)."""

import hashlib
import hmac
import re

_ADDRESS = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,189}\.[^@\s]{2,}$")
MAX_ADDRESS = 254


def normalize(address: str) -> str | None:
    """The address in one form (trimmed, lower case), or ``None`` if it is not an address."""
    cleaned = address.strip().lower()
    if len(cleaned) > MAX_ADDRESS or not _ADDRESS.match(cleaned):
        return None
    return cleaned


def login_key(vault_key: str) -> bytes:
    """The key of the lookup hash: derived from the vault key, so one secret protects both."""
    return hashlib.sha256(b"hirelign-login-hash:" + vault_key.encode()).digest()


def login_hash(key: bytes, address: str) -> str:
    """An HMAC-SHA256 of the normalized address: it finds the account, and cannot be turned back."""
    return hmac.new(key, address.encode(), hashlib.sha256).hexdigest()
