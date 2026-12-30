"""A fake CRM v6 engine API for the F5 tests (G11). It never calls a real CRM.

It keeps the contract of EKLENTI-PLANI §6 (spec/F5-SPEC.md §4): a candidate per ``external_id``,
activities keyed by ``event_id`` (the same id and body again: ``created`` false; the same id and
another body: 409), the marketing choice, the career statement and the erasure. Two ways in:

* ``FakeTransport``: in process, for the sender (``request(method, path, body)``), with a script of
  failures (``"ok"``, a status code, ``"lose"`` = processed but the reply is lost, an exception).
* ``FakeCrmServer``: a real HTTP server on 127.0.0.1, which checks ``X-Engine-Key``.

The application is not imported here, so the helper works before the code exists.
"""

import json
import re
import socket
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from typing import Any, cast

ENGINE_KEY = "test-engine-key-not-a-secret-5521"
PREFIX = "/api/v1/engine"


@dataclass
class Seen:
    """One request the fake CRM received."""

    method: str
    path: str
    body: dict[str, Any] | None
    headers: dict[str, str]


@dataclass
class FakeCrm:
    """The state of the fake CRM, and the requests it saw (in order)."""

    candidates: dict[str, str] = field(default_factory=dict)  # external_id -> candidate_id
    names: dict[str, str] = field(default_factory=dict)
    allow: dict[str, bool] = field(default_factory=dict)
    activities: dict[str, dict[str, Any]] = field(default_factory=dict)  # event_id -> body
    careers: list[dict[str, Any]] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    messages: list[dict[str, Any]] = field(default_factory=list)  # the contact form
    seen: list[Seen] = field(default_factory=list)
    script: list[Any] = field(default_factory=list)
    _made: int = 0

    def note(
        self, method: str, path: str, body: dict[str, Any] | None, headers: dict[str, str]
    ) -> None:
        self.seen.append(Seen(method, path, body, {k.lower(): v for k, v in headers.items()}))

    def paths(self) -> list[str]:
        return [f"{item.method} {item.path}" for item in self.seen]

    def handle(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, Any] | None]:
        self.note(method, path, body, headers or {})
        data = body or {}
        if method == "POST" and path == "/api/v1/contact":  # the site's form: no candidate
            self.messages.append(dict(data))
            return 201, {"receipt": f"HL-{len(self.messages):06d}", "id": "internal"}
        refused = _refuse(method, path, data)
        if refused:
            return 422, {"detail": refused}
        if method == "POST" and path == f"{PREFIX}/candidate":
            external = str(data["external_id"])
            if external in self.candidates:
                return 200, {"candidate_id": self.candidates[external], "created": False}
            self._made += 1
            made = f"crm-{self._made}"
            self.candidates[external] = made
            self.names[external] = str(data.get("name"))
            self.allow[external] = bool(data.get("allow"))
            return 201, {"candidate_id": made, "created": True}
        if method == "POST" and path == f"{PREFIX}/activity":
            if data.get("candidate_id") not in self.candidates.values():
                return 404, {"detail": "no such candidate"}
            event = str(data["event_id"])
            if event in self.activities:
                if self.activities[event] == data:
                    return 200, {"created": False}
                return 409, {"detail": "the same event_id with another body"}
            self.activities[event] = dict(data)
            return 201, {"created": True}
        consent = re.fullmatch(rf"{PREFIX}/candidates/([^/]+)/consent", path)
        if method == "PUT" and consent:
            if consent[1] not in self.candidates:
                return 404, {"detail": "no such candidate"}
            self.allow[consent[1]] = bool(data["allow"])
            return 200, {"allow": self.allow[consent[1]]}
        if method == "POST" and path == f"{PREFIX}/career":
            if data.get("candidate_id") not in self.candidates.values():
                return 404, {"detail": "no such candidate"}
            self.careers.append(dict(data))
            return 201, {"created": True}
        erase = re.fullmatch(rf"{PREFIX}/candidates/([^/]+)", path)
        if method == "DELETE" and erase:
            if erase[1] not in self.candidates:
                return 404, {"detail": "no such candidate"}
            gone = self.candidates.pop(erase[1])
            self.activities = {
                key: value
                for key, value in self.activities.items()
                if value.get("candidate_id") != gone
            }
            self.careers = [item for item in self.careers if item.get("candidate_id") != gone]
            self.deleted.append(erase[1])
            return 204, None
        return 404, {"detail": "no such route"}


# CRM v6 (docs/openapi.json, backend/forms.py): every engine body is extra="forbid".
_FIELDS = {
    "candidate": {"external_id", "name", "job", "allow"},
    "activity": {
        "event_id",
        "candidate_id",
        "kind",
        "success",
        "ms",
        "tokens",
        "score",
        "target_position",
        "source",
        "trigger",
        "required",
        "missing",
    },
    "career": {"candidate_id", "state"},
    "consent": {"allow"},
}
_EVENT_ID = re.compile(r"^[a-zA-Z0-9_-]{1,80}$")
_SKILL = re.compile(r"[\w #+./&-]{1,60}")


def _skill_lists(data: dict[str, Any]) -> str | None:
    """CRM v6 ``forms.py``: <= 80 names of the skill pattern, ``missing`` inside ``required``."""
    for key in ("required", "missing"):
        names = data.get(key, [])
        if len(names) > 80:
            return f"{key} too long"
        for name in names:
            if not _SKILL.fullmatch(name) or not name.strip():
                return f"{key}: bad skill name"
    if not set(data.get("missing", [])) <= set(data.get("required", [])):
        return "missing must be inside required"
    return None


CAREER_STATES = ("İş arıyorum", "Başvurdum", "Mülakattayım", "İş buldum", "Ara verdim")


def _refuse(method: str, path: str, data: dict[str, Any]) -> str | None:
    """What CRM v6 would answer 422 for, or ``None``."""
    if method == "POST" and path == f"{PREFIX}/candidate":
        kind = "candidate"
    elif method == "POST" and path == f"{PREFIX}/activity":
        kind = "activity"
        if not _EVENT_ID.fullmatch(str(data.get("event_id", ""))):
            return "event_id"
        if "score" in data and type(data["score"]) is not float:
            return "score must be a float (strict)"
        if len(str(data.get("source") or "")) > 60:
            return "source too long"
        listed = _skill_lists(data)
        if listed:
            return listed
    elif method == "POST" and path == f"{PREFIX}/career":
        kind = "career"
        if data.get("state") not in CAREER_STATES:
            return "state"
    elif method == "PUT" and path.endswith("/consent"):
        kind = "consent"
    else:
        return None
    extra = set(data) - _FIELDS[kind]
    return f"extra fields: {sorted(extra)}" if extra else None


class FakeTransport:
    """The sender's transport, in process: ``await request(method, path, body)``.

    ``crm.script`` is used up one item per request: ``"ok"`` (answer normally), an ``int`` (answer
    with that status, nothing is processed), ``"lose"`` (processed, then a ``TimeoutError``: the
    reply was lost), or an exception (raised, nothing is processed).
    """

    def __init__(self, crm: FakeCrm) -> None:
        self.crm = crm

    async def request(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> SimpleNamespace:
        item: Any = self.crm.script.pop(0) if self.crm.script else "ok"
        if isinstance(item, BaseException):
            self.crm.note(method, path, body, {})
            raise item
        if isinstance(item, int):
            self.crm.note(method, path, body, {})
            return SimpleNamespace(status=item, body={"detail": "scripted"})
        status, answer = self.crm.handle(method, path, body)
        if item == "lose":
            raise TimeoutError("the reply was lost")
        return SimpleNamespace(status=status, body=answer)


class FakeCrmServer:
    """The fake CRM behind a real HTTP server on 127.0.0.1 (a free port), checking the key."""

    def __init__(self, crm: FakeCrm | None = None, key: str = ENGINE_KEY) -> None:
        self.crm = crm or FakeCrm()
        self.key = key
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        assert self._server is not None
        return f"http://127.0.0.1:{self._server.server_address[1]}"

    def __enter__(self) -> "FakeCrmServer":
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _answer(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                body = json.loads(raw.decode("utf-8")) if raw else None
                headers = {key: value for key, value in self.headers.items()}
                if self.headers.get("X-Engine-Key") != outer.key:
                    outer.crm.note(self.command, self.path, body, headers)
                    status, answer = 403, cast(dict[str, Any] | None, {"detail": "forbidden"})
                else:
                    status, answer = outer.crm.handle(self.command, self.path, body, headers)
                data = b"" if answer is None else json.dumps(answer).encode("utf-8")
                self.send_response(status)
                if data:
                    self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if data:
                    self.wfile.write(data)

            do_POST = do_PUT = do_DELETE = _answer  # noqa: N815

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return  # quiet

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        assert self._server is not None
        self._server.shutdown()
        self._server.server_close()


def closed_port_url() -> str:
    """An address on 127.0.0.1 where nothing listens (the port was free a moment ago)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    return f"http://127.0.0.1:{port}"
