"""The one place that makes outgoing HTTP requests for the job search (standard library only).

A request never follows a redirect (a redirect can lead anywhere, inside the network too), reads at
most ``max_bytes`` of the answer, and fails with one fixed message: no address, no key and no text
of the other side ever reaches an error or a log.
"""

import asyncio
import ipaddress
import json
import socket
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urlsplit


class HttpError(Exception):
    """The request could not be made (no answer, a timeout, a bad address). Fixed message."""


@dataclass(frozen=True)
class HttpResponse:
    status: int
    body: bytes

    def json(self) -> Any:
        """The body as JSON; ``HttpError`` if it is not."""
        try:
            return json.loads(self.body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise HttpError("The answer was not JSON.") from None


class HttpClient(Protocol):
    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        json_body: object | None = None,
        timeout: float,
        read_body: bool = True,
        max_bytes: int = 2_000_000,
    ) -> HttpResponse: ...

    async def is_public_url(self, url: str) -> bool:
        """True only for an https address that points to the public internet (see below)."""
        ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:  # noqa: D102
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


class UrllibClient:
    """The real client: ``urllib`` in a worker thread, so the event loop is never blocked."""

    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        json_body: object | None = None,
        timeout: float,
        read_body: bool = True,
        max_bytes: int = 2_000_000,
    ) -> HttpResponse:
        return await asyncio.to_thread(
            self._blocking, method, url, headers or {}, json_body, timeout, read_body, max_bytes
        )

    async def is_public_url(self, url: str) -> bool:
        return await is_public_https_url(url)

    @staticmethod
    def _blocking(
        method: str,
        url: str,
        headers: Mapping[str, str],
        json_body: object | None,
        timeout: float,
        read_body: bool,
        max_bytes: int,
    ) -> HttpResponse:
        data = None if json_body is None else json.dumps(json_body).encode("utf-8")
        all_headers = {"User-Agent": "Hirelign/1.0 (+job search)", **headers}
        if data is not None:
            all_headers.setdefault("Content-Type", "application/json")
        request = urllib.request.Request(url, data=data, headers=all_headers, method=method)
        try:
            with _OPENER.open(request, timeout=timeout) as response:  # noqa: S310
                body = response.read(max_bytes) if read_body else b""
                return HttpResponse(status=int(response.status), body=body)
        except urllib.error.HTTPError as error:  # an answer with a status (a 3xx is not followed)
            body = b""
            if read_body:
                try:
                    body = error.read(max_bytes)
                except OSError:
                    body = b""
            return HttpResponse(status=int(error.code), body=body)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            raise HttpError("The request could not be made.") from None


async def is_public_https_url(url: str) -> bool:
    """True only for an ``https`` address whose host resolves to public addresses only.

    A listing link comes from outside, and the server will touch it to see if it is alive: it must
    never be an address inside the network (localhost, a private range, a cloud metadata address).
    """
    parts = urlsplit(url)
    host = parts.hostname
    if parts.scheme != "https" or not host or parts.username or parts.password:
        return False
    try:
        infos = await asyncio.to_thread(socket.getaddrinfo, host, parts.port or 443, 0, 1)
    except OSError:
        return False
    try:
        return bool(infos) and all(
            ipaddress.ip_address(str(info[4][0])).is_global for info in infos
        )
    except ValueError:
        return False
