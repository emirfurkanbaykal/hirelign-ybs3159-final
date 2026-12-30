"""The HTTP client of the web interface: the only code that talks to the backend.

Every failure (no connection, a timeout, a 4xx or 5xx answer, an answer that is not what the API
promises) becomes a ``BackendError`` carrying a message that is safe and friendly to show. Nothing
else leaves this module: no stack trace, no response body, no token, no password.

The CV travels as the body of the request, from memory (``BytesIO``): no file is written.
"""

import io
import re
from dataclasses import dataclass
from typing import Any, Literal

import httpx2

from frontend.match import MatchResult, UnexpectedAnswer, parse_match_result
from frontend.optimize import OptimizeResult, parse_optimize_result

ErrorKind = Literal[
    "unreachable",
    "timeout",
    "unauthorized",
    "consent_required",
    "policy_mismatch",
    "rejected",
    "unavailable",
    "server",
    "bad_response",
]

PARSE_PATH = "/api/v1/cv/parse"
LOGIN_PATH = "/api/v1/auth/login"
CONSENT_PATH = "/api/v1/consent/me"
ANALYZE_PATH = "/api/v1/match/analyze"
OPTIMIZE_PATH = "/api/v1/match/optimize"
RENDER_PATH = "/api/v1/cv/render"
DELETE_ACCOUNT_PATH = "/api/v1/users/me"
PDF_SIGNATURE = b"%PDF-"

# The backend does not need the real file name (it can hold a person's name): a fixed one is sent.
UPLOAD_NAME = "cv.pdf"
MAX_MESSAGE_CHARS = 300
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class BackendError(Exception):
    """A failed call to the backend. ``user_message`` is safe to show as it is."""

    def __init__(self, user_message: str, *, kind: ErrorKind, status: int | None = None) -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.kind: ErrorKind = kind
        self.status = status


@dataclass(frozen=True)
class AccessToken:
    access_token: str
    expires_in: int

    def __repr__(self) -> str:  # a token must not end up in a log line by accident
        return f"AccessToken(expires_in={self.expires_in})"


@dataclass(frozen=True)
class ConsentInfo:
    active_policy_version: str
    accepted_policy_version: str | None
    accepted_at: str | None
    consent_required: bool


def _safe_text(value: object) -> str | None:
    """A message the backend wrote, cleaned for display (it is data, not markup)."""
    if not isinstance(value, str):
        return None
    text = _CONTROL.sub(" ", value).strip()
    return text[:MAX_MESSAGE_CHARS] or None


def _error_body(response: httpx2.Response) -> tuple[str | None, str | None, str | None]:
    """(message, code, request id) of the API's uniform error body, when it has one."""
    try:
        body = response.json()
    except ValueError:
        return None, None, None
    if not isinstance(body, dict):
        return None, None, None
    return (
        _safe_text(body.get("error")),
        _safe_text(body.get("code")),
        _safe_text(body.get("request_id")),
    )


def error_for(response: httpx2.Response, *, signing_in: bool = False) -> BackendError:
    """Turn an unsuccessful answer into the error to show."""
    status = response.status_code
    message, code, request_id = _error_body(response)

    if status == 401:
        text = (
            "Incorrect username or password."
            if signing_in
            else "Your session has expired. Please sign in again."
        )
        return BackendError(text, kind="unauthorized", status=status)
    if status == 403 and code == "consent_required":
        return BackendError(
            "Please accept the current privacy policy (sidebar) to continue.",
            kind="consent_required",
            status=status,
        )
    if status == 409 and code == "policy_version_mismatch":
        return BackendError(
            "The privacy policy has just been updated. Please review and accept the new version.",
            kind="policy_mismatch",
            status=status,
        )
    if status == 429:
        return BackendError(
            "Too many requests. Please wait a moment and try again.",
            kind="rejected",
            status=status,
        )
    if status in {502, 503, 504}:
        return BackendError(
            "The analysis service is temporarily unavailable. Please try again in a few minutes.",
            kind="unavailable",
            status=status,
        )
    if status >= 500:
        reference = f" (reference: {request_id})" if request_id else ""
        return BackendError(
            f"The service ran into a problem. Please try again later{reference}.",
            kind="server",
            status=status,
        )
    return BackendError(
        message or f"The request was not accepted (error {status}).",
        kind="rejected",
        status=status,
    )


class BackendClient:
    """Calls the CookiEZ.ai API. One short-lived connection per call; nothing is kept."""

    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 120.0,
        optimize_timeout: float | None = None,
        transport: httpx2.BaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        # The optimization is the longest call (several model calls, one after the other): it is
        # given more time than the rest, never less, so a slow answer is not shown as a failure.
        self._optimize_timeout = max(timeout, optimize_timeout or timeout)
        self._transport = transport

    def _request(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        signing_in: bool = False,
        timeout: float | None = None,
        accept: str = "application/json",
        **kwargs: Any,
    ) -> httpx2.Response:
        headers = {"Accept": accept}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        try:
            # No redirects are followed: the token must not be sent to another address.
            with httpx2.Client(
                base_url=self._base_url,
                timeout=self._timeout if timeout is None else timeout,
                transport=self._transport,
                follow_redirects=False,
            ) as http:
                response = http.request(method, path, headers=headers, **kwargs)
        except httpx2.TimeoutException:
            raise BackendError(
                "The backend took too long to answer. Please try again.", kind="timeout"
            ) from None
        except httpx2.ConnectError:
            raise BackendError(
                f"Cannot reach the backend at {self._base_url}. "
                "Check that it is running and that BACKEND_URL is correct.",
                kind="unreachable",
            ) from None
        except httpx2.HTTPError:
            raise BackendError(
                "The connection to the backend failed. Please try again.", kind="unreachable"
            ) from None
        if response.status_code >= 400:
            raise error_for(response, signing_in=signing_in)
        return response

    def _send(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        signing_in: bool = False,
        timeout: float | None = None,
        **kwargs: Any,
    ) -> Any:
        response = self._request(
            method, path, token=token, signing_in=signing_in, timeout=timeout, **kwargs
        )
        try:
            return response.json()
        except ValueError:
            raise _unexpected(response.status_code) from None

    def login(self, username: str, password: str) -> AccessToken:
        body = self._send(
            "POST",
            LOGIN_PATH,
            signing_in=True,
            data={"username": username, "password": password},
        )
        token = body.get("access_token") if isinstance(body, dict) else None
        expires = body.get("expires_in") if isinstance(body, dict) else None
        if not isinstance(token, str) or not token or not isinstance(expires, int):
            raise _unexpected(200)
        return AccessToken(access_token=token, expires_in=expires)

    def consent_status(self, token: str) -> ConsentInfo:
        return _consent(self._send("GET", CONSENT_PATH, token=token))

    def accept_policy(
        self, token: str, policy_version: str, *, explicit_consent: bool, abroad_transfer: bool
    ) -> ConsentInfo:
        """Send the boxes exactly as the person ticked them; no consent is ever filled in."""
        body = {
            "policy_version": policy_version,
            "explicit_consent": explicit_consent,
            "abroad_transfer": abroad_transfer,
        }
        return _consent(
            self._send("PUT", CONSENT_PATH, token=token, json=body)
        )

    def parse_cv(self, token: str, pdf: bytes) -> dict[str, Any]:
        """POST the PDF to ``/api/v1/cv/parse`` and return the structured CV (a JSON object)."""
        buffer = io.BytesIO(pdf)
        body = self._send(
            "POST",
            PARSE_PATH,
            token=token,
            files={"file": (UPLOAD_NAME, buffer, "application/pdf")},
        )
        if not isinstance(body, dict):
            raise _unexpected(200)
        return body

    def analyze_match(
        self, token: str, cv: dict[str, Any], job_text: str, language: str
    ) -> MatchResult:
        """POST the parsed CV and the pasted posting to ``/api/v1/match/analyze``."""
        body = self._send(
            "POST",
            ANALYZE_PATH,
            token=token,
            json={"cv": cv, "job_text": job_text, "language": language},
        )
        try:
            return parse_match_result(body)
        except UnexpectedAnswer:
            raise _unexpected(200) from None

    def optimize_match(
        self,
        token: str,
        cv: dict[str, Any],
        job: dict[str, Any],
        language: str,
        company_name: str | None = None,
    ) -> OptimizeResult:
        """POST the CV and the posting as ``/analyze`` read it to ``/api/v1/match/optimize``."""
        payload: dict[str, Any] = {"cv": cv, "job": job, "language": language}
        if company_name:
            payload["company_name"] = company_name
        body = self._send(
            "POST", OPTIMIZE_PATH, token=token, timeout=self._optimize_timeout, json=payload
        )
        try:
            return parse_optimize_result(body)
        except UnexpectedAnswer:
            raise _unexpected(200) from None

    def render_pdf(
        self, token: str, cv: dict[str, Any], language: str, include_references: bool = True
    ) -> bytes:
        """POST a CV to ``/api/v1/cv/render`` and return the PDF (bytes, kept in memory only).

        ``include_references`` is sent as chosen: ``False`` leaves the references out of the PDF.
        """
        response = self._request(
            "POST",
            RENDER_PATH,
            token=token,
            accept="application/pdf",
            json={"cv": cv, "language": language, "include_references": include_references},
        )
        data = response.content
        if not data.startswith(PDF_SIGNATURE):
            raise _unexpected(response.status_code)
        return data

    def delete_account(self, token: str) -> None:
        """``DELETE /api/v1/users/me``: erase the account of the token, for good (204)."""
        response = self._request("DELETE", DELETE_ACCOUNT_PATH, token=token)
        if response.status_code != 204:
            raise _unexpected(response.status_code)


def _unexpected(status: int) -> BackendError:
    return BackendError(
        "The backend sent an answer this page does not understand.",
        kind="bad_response",
        status=status,
    )


def _consent(body: object) -> ConsentInfo:
    if not isinstance(body, dict):
        raise _unexpected(200)
    active = body.get("active_policy_version")
    accepted = body.get("accepted_policy_version")
    accepted_at = body.get("accepted_at")
    required = body.get("consent_required")
    if (
        not isinstance(active, str)
        or not isinstance(required, bool)
        or not (accepted is None or isinstance(accepted, str))
        or not (accepted_at is None or isinstance(accepted_at, str))
    ):
        raise _unexpected(200)
    return ConsentInfo(active, accepted, accepted_at, required)
