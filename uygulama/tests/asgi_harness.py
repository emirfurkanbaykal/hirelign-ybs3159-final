"""Call an ASGI application by hand, and count how much of the request body it reads.

``TestClient`` hands the whole body to the application before it starts, so it cannot tell
whether the application read it. Here the body is given chunk by chunk, on demand: ``receives`` is
how many chunks the application really asked for.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Reply:
    status: int = 0
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""
    receives: int = 0  # how many pieces of the request body the application asked for

    @property
    def json(self) -> Any:
        import json

        return json.loads(self.body)


async def post(
    app: Any,
    path: str,
    *,
    headers: dict[str, str],
    chunks: Iterable[bytes],
    declare_length: bool = True,
    disconnect_at_end: bool = False,
    method: str = "POST",
) -> Reply:
    """POST ``chunks`` to ``app``. The body is handed over one chunk per ``receive()``."""
    queue = list(chunks)
    reply = Reply()
    total = sum(len(piece) for piece in queue)
    raw_headers = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
    if declare_length:
        raw_headers.append((b"content-length", str(total).encode()))
    else:
        raw_headers.append((b"transfer-encoding", b"chunked"))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": raw_headers,
        "server": ("testserver", 80),
        "client": ("127.0.0.1", 50000),
        "root_path": "",
    }

    async def receive() -> dict[str, Any]:
        if not queue:
            return {"type": "http.disconnect"}
        reply.receives += 1
        piece = queue.pop(0)
        more = bool(queue) or disconnect_at_end  # the client leaves without finishing
        return {"type": "http.request", "body": piece, "more_body": more}

    async def send(message: dict[str, Any]) -> None:
        if message["type"] == "http.response.start":
            reply.status = message["status"]
            reply.headers = {k.decode().lower(): v.decode() for k, v in message["headers"]}
        elif message["type"] == "http.response.body":
            reply.body += message.get("body", b"")

    await app(scope, receive, send)
    return reply


def multipart(
    *,
    filename: str | None = "cv.pdf",
    content_type: str | None = "application/pdf",
    data: bytes = b"",
    name: str = "file",
    boundary: str = "BOUNDARY-7d8f",
    extra_fields: tuple[tuple[str, str], ...] = (),
) -> tuple[str, bytes, bytes, bytes]:
    """The pieces of a multipart body: (content type, head of the file part, its data, the rest)."""
    disposition = f'form-data; name="{name}"'
    if filename is not None:
        disposition += f'; filename="{filename}"'
    head = f"--{boundary}\r\nContent-Disposition: {disposition}\r\n"
    if content_type is not None:
        head += f"Content-Type: {content_type}\r\n"
    head += "\r\n"
    tail = ""
    for field_name, value in extra_fields:
        field_head = f'form-data; name="{field_name}"'
        tail += f"\r\n--{boundary}\r\nContent-Disposition: {field_head}\r\n\r\n{value}"
    tail += f"\r\n--{boundary}--\r\n"
    return f"multipart/form-data; boundary={boundary}", head.encode(), data, tail.encode()


def split(data: bytes, size: int) -> list[bytes]:
    return [data[i : i + size] for i in range(0, len(data), size)] or [b""]
