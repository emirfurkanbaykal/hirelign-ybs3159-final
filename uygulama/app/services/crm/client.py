"""The transport to the CRM engine API (F5): ``urllib`` in a worker thread, no new dependency.

An answer with a status (even 4xx or 5xx) is a ``CrmReply``; no answer at all is a
``CrmUnreachableError`` (an ``OSError``) with one fixed message. The engine key is sent in the
``X-Engine-Key`` header only: it is never in an error, a ``repr`` or a log.
"""

import asyncio
import http.client
import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import SecretStr

_MAX_REPLY_BYTES = 1_000_000


class CrmUnreachableError(OSError):
    """The CRM did not answer (connection, timeout, a bad address). Fixed message."""


@dataclass(frozen=True)
class CrmReply:
    """The status of the answer and its JSON body (``None`` if it has none)."""

    status: int
    body: Any


class CrmTransport(Protocol):
    async def request(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        """An object with ``status`` and ``body``; ``OSError`` if the CRM cannot be reached."""
        ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:  # noqa: D102
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _parse(raw: bytes) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None


class UrllibCrmTransport:
    """The real transport. Redirects are not followed."""

    def __init__(self, base_url: str, engine_key: SecretStr, timeout: float) -> None:
        self._base = base_url.rstrip("/")
        self._key = engine_key
        self._timeout = timeout

    def __repr__(self) -> str:
        return "UrllibCrmTransport()"

    async def request(self, method: str, path: str, body: dict[str, Any] | None = None) -> CrmReply:
        return await asyncio.to_thread(self._blocking, method, path, body)

    def _blocking(self, method: str, path: str, body: dict[str, Any] | None) -> CrmReply:
        headers = {"X-Engine-Key": self._key.get_secret_value(), "Accept": "application/json"}
        data: bytes | None = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        try:
            request = urllib.request.Request(  # noqa: S310
                self._base + path, data=data, headers=headers, method=method
            )
            with _OPENER.open(request, timeout=self._timeout) as response:  # noqa: S310
                return CrmReply(
                    int(response.status), _parse(response.read(_MAX_REPLY_BYTES))
                )
        except urllib.error.HTTPError as error:
            try:
                raw = error.read(_MAX_REPLY_BYTES)
            except OSError:
                raw = b""
            return CrmReply(int(error.code), _parse(raw))
        except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException):
            raise CrmUnreachableError("The CRM could not be reached.") from None
