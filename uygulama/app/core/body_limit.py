"""A limit on the size of a request body, kept before the application reads any of it.

FastAPI reads and parses the whole body of a JSON or form request **before** it checks the token
(measured: a 5 MB body from a client with no token is read to the last byte, and answered with a
401). So the limit has to stand in front of the application: a body that says it is too large is
refused without a byte of it being read, and one that does not say, or lies, is cut off as it
passes the limit. The answer is the standard error body, with the request id.

A route that reads its own body with a limit of its own (the CV upload) is listed as ``exempt``.
"""

from collections.abc import Collection, Mapping
from typing import Any

from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import _error_response
from app.core.exceptions import PayloadTooLargeError

METHODS_WITH_A_BODY = frozenset({"POST", "PUT", "PATCH"})


class BodyLimitMiddleware:
    """Refuses a request body over ``max_bytes`` with a 413."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        max_bytes: int,
        exempt_paths: Collection[str] = (),
        path_limits: Mapping[str, int] | None = None,
    ) -> None:
        self.app = app
        self._max_bytes = max_bytes
        self._exempt = frozenset(exempt_paths)
        self._path_limits = dict(path_limits or {})  # a route with a limit of its own (larger)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] not in METHODS_WITH_A_BODY
            or scope["path"] in self._exempt
        ):
            await self.app(scope, receive, send)
            return
        limit = self._path_limits.get(scope["path"], self._max_bytes)
        declared = _declared_length(scope)
        if declared is not None and declared > limit:
            await self._refuse(scope, receive, send, limit)  # not one byte of the body is read
            return

        received = 0
        exceeded = False
        refused = False

        async def counted_receive() -> Message:
            nonlocal received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    exceeded = True
                    return {"type": "http.disconnect"}  # the application is given no more
            return message

        async def guarded_send(message: Message) -> None:
            nonlocal refused
            if not exceeded:
                await send(message)
                return
            if not refused:  # the application answers the broken read: answer 413 instead
                refused = True
                await self._refuse(scope, receive, send, limit)

        try:
            await self.app(scope, counted_receive, guarded_send)
        except Exception:
            if not exceeded:
                raise
            if not refused:  # the application failed on the body that was cut: say why
                await self._refuse(scope, receive, send, limit)

    async def _refuse(self, scope: Scope, receive: Receive, send: Send, limit: int) -> None:
        limit_kb = limit // 1024
        request = Request(scope, receive)
        response = _error_response(
            request,
            status=PayloadTooLargeError.http_status,
            error=f"The request is larger than the allowed {limit_kb} KB.",
            code=PayloadTooLargeError.code,
        )
        await response(scope, receive, send)


def _declared_length(scope: Scope) -> int | None:
    for name, value in scope.get("headers", []):
        if name == b"content-length":
            text: Any = value.decode("latin-1")
            return int(text) if text.isdigit() else None
    return None
