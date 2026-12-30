"""The link of "stop these e-mails": a signed token that names the account and nothing else.

It needs no sign-in (the person opens it from their mailbox). It can only do one thing: switch the
e-mails of that account's alert off. Signed with the key of the access tokens, but with a purpose
that an access token never has (the signing itself lives in ``app.core.security``).
"""

import uuid
from datetime import datetime, timedelta

from app.core.security import make_purpose_token, read_purpose_token

PURPOSE = "alert_unsubscribe"
LIFETIME = timedelta(days=366)


def make_token(secret: str, user_id: uuid.UUID, now: datetime | None = None) -> str:
    return make_purpose_token(secret, PURPOSE, user_id, LIFETIME, now)


def read_token(secret: str, token: str) -> uuid.UUID | None:
    """The account the token names, or ``None`` if it is forged, expired or for another purpose."""
    return read_purpose_token(secret, PURPOSE, token)


def link(base_url: str, token: str) -> str:
    return f"{base_url.rstrip('/')}/api/v1/unsubscribe?token={token}"
