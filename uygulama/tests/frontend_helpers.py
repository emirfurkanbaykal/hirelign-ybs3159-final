"""Shared pieces of the web-interface tests: a fake backend behind ``httpx2.MockTransport``."""

import json
from collections.abc import Callable
from typing import Any

import httpx2

from app.core.config import DEFAULT_PRIVACY_POLICY_VERSION
from frontend.client import BackendClient

BASE = "http://backend.test"
PASSWORD = "correct-horse-battery"
PDF = b"%PDF-1.4\n% a tiny test document\n%%EOF\n"
CV = {"personal": {"full_name": "Ada Test"}, "skills": ["python"]}
POLICY = DEFAULT_PRIVACY_POLICY_VERSION  # the version in force (the default setting)

JOB_TEXT = (
    "Senior Backend Developer. We are looking for a developer with Python, FastAPI and "
    "PostgreSQL. Docker is a must. Kubernetes is a plus."
)
BAND_OF = {"RED": "Poor match", "YELLOW": "Possible match", "GREEN": "Strong match"}

Handler = Callable[[httpx2.Request], httpx2.Response]


def client_for(handler: Handler, *, timeout: float = 5.0) -> BackendClient:
    return BackendClient(BASE, timeout=timeout, transport=httpx2.MockTransport(handler))


def analysis_body(
    score: int = 85,
    color: str = "GREEN",
    *,
    missing: list[str] | None = None,
    improvable: list[str] | None = None,
    message: str = "A strong match.",
    allowed: bool | None = None,
    gaps: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """An ``AnalyzeResponse`` as the API sends it (a test checks it against the real model)."""
    return {
        "job": {"job_title": "Senior Backend Developer", "mandatory_skills": ["Python"]},
        "scoring": {
            "score": score,
            "missing_critical_skills": missing or [],
            "improvable_points": improvable or [],
            "rationale": "The score comes from the skills.",
            "breakdown": {
                "mandatory_total": 4,
                "mandatory_met": 4 - len(missing or []),
                "preferred_total": 2,
                "preferred_met": 2 - len(improvable or []),
                "skill_score": 80.0,
                "critical_penalty": 0.0,
                "experience": {
                    "required_years": 3,
                    "found_years": 4.5,
                    "verified": True,
                    "multiplier": 1.0,
                },
                "ceiling_applied": False,
                "cap_applied": False,
                "raw_score": 80.0,
                "gaps": gaps or [],
            },
        },
        "decision": {
            "score": score,
            "status": {"RED": "LOCKED", "YELLOW": "WARNING_ACTIVE", "GREEN": "APPROVED"}[color],
            "color_code": color,
            "user_message": message,
            "optimization_unlocked": color == "GREEN",
        },
        "optimization_allowed": (color != "RED") if allowed is None else allowed,
    }


ORIGINAL_BULLETS = ["Built APIs", "Wrote tests"]
TAILORED_BULLETS = ["Built FastAPI services used by 3 teams", "Wrote pytest suites (90% coverage)"]
LETTER_TEXT = "Dear Acme Hiring Team,\n\nOne.\n\nTwo.\n\nThree.\n\nSincerely,\nAda Test"
PDF_OUT = b"%PDF-1.7\n% the rendered CV\n%%EOF\n"


def optimize_body(
    *,
    status: str = "optimized",
    before: int = 65,
    after: int = 90,
    letter: str | None = LETTER_TEXT,
    letter_status: str = "generated",
    warning: str | None = None,
    bullets: list[str] | None = None,
    cv_extra: dict[str, Any] | None = None,
    fallback_items: int | None = None,
    fallback_where: list[str] | None = None,
) -> dict[str, Any]:
    """An ``OptimizeResponse`` as the API sends it, reduced to what the page reads.

    (``test_frontend_contract`` reads the real one over a socket: this shape is checked there.)
    """
    cv = {
        "summary": "Tailored summary.",
        "work_experience": [
            {
                "company": "Acme",
                "job_title": "Developer",
                "bullet_points": bullets if bullets is not None else TAILORED_BULLETS,
            }
        ],
    }
    cv.update(cv_extra or {})
    uplift = None
    if status == "optimized":
        uplift = {
            "original_score": before,
            "optimized_score": after,
            "delta": after - before,
            "message": "Your score went up.",
            "surfaced_skills": ["Docker"],
            "stuffing": {"detected": False, "keywords": [], "penalty": 0},
        }
    cover = None
    if letter is not None and status == "optimized":
        cover = {
            "status": letter_status,
            "letter": {"content": letter} if letter_status != "unavailable" else None,
            "warning": None if letter_status == "generated" else "The letter is a plain template.",
        }
    return {
        "decision": {"color_code": "GREEN"},
        "outcome": {
            "cv": cv,
            "tailoring": {"status": status, "warning": warning}
            | ({} if fallback_items is None else {"fallback_items": fallback_items})
            | ({} if fallback_where is None else {"fallback_where": fallback_where}),
            "baseline": {"score": before},
            "uplift": uplift,
            "cover_letter": cover,
        },
    }


def consent_body(*, required: bool, accepted: str | None = None) -> dict[str, Any]:
    return {
        "active_policy_version": POLICY,
        "accepted_policy_version": accepted,
        "accepted_at": None,
        "consent_required": required,
    }


def error_body(message: str, code: str, request_id: str | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"error": message, "code": code}
    if request_id:
        body["request_id"] = request_id
    return body


class FakeBackend:
    """A backend that answers like the real one for the calls the page makes, and keeps a log."""

    def __init__(self, *, accepted: bool = True) -> None:
        self.accepted = accepted
        self.calls: list[tuple[str, str]] = []
        self.parse_bodies: list[bytes] = []
        self.parse_answer: Callable[[], httpx2.Response] = lambda: httpx2.Response(200, json=CV)
        self.analyze_bodies: list[dict[str, Any]] = []
        self.analyze_answer: Callable[[], httpx2.Response] = lambda: httpx2.Response(
            200, json=analysis_body()
        )
        self.optimize_bodies: list[dict[str, Any]] = []
        self.optimize_answer: Callable[[], httpx2.Response] = lambda: httpx2.Response(
            200, json=optimize_body()
        )
        self.deletes = 0
        self.delete_answer: Callable[[], httpx2.Response] = lambda: httpx2.Response(
            204, headers={"cache-control": "no-store"}
        )
        self.render_bodies: list[dict[str, Any]] = []
        self.render_answer: Callable[[], httpx2.Response] = lambda: httpx2.Response(
            200, content=PDF_OUT, headers={"content-type": "application/pdf"}
        )

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        route = (request.method, request.url.path)
        self.calls.append(route)
        if route == ("POST", "/api/v1/auth/login"):
            if f"password={PASSWORD}" not in request.content.decode():
                return httpx2.Response(401, json=error_body("no", "not_authenticated"))
            return httpx2.Response(
                200, json={"access_token": "tok", "token_type": "bearer", "expires_in": 3600}
            )
        if request.headers.get("authorization") != "Bearer tok":
            return httpx2.Response(401, json=error_body("no", "not_authenticated"))
        if route == ("GET", "/api/v1/consent/me"):
            return httpx2.Response(200, json=self._consent())
        if route == ("PUT", "/api/v1/consent/me"):
            assert json.loads(request.content) == {
                "policy_version": POLICY,
                "explicit_consent": True,
                "abroad_transfer": True,
            }
            self.accepted = True
            return httpx2.Response(200, json=self._consent())
        if route == ("POST", "/api/v1/cv/parse"):
            self.parse_bodies.append(request.content)
            return self.parse_answer()
        if route == ("POST", "/api/v1/match/analyze"):
            self.analyze_bodies.append(json.loads(request.content))
            return self.analyze_answer()
        if route == ("DELETE", "/api/v1/users/me"):
            self.deletes += 1
            return self.delete_answer()
        if route == ("POST", "/api/v1/match/optimize"):
            self.optimize_bodies.append(json.loads(request.content))
            return self.optimize_answer()
        if route == ("POST", "/api/v1/cv/render"):
            self.render_bodies.append(json.loads(request.content))
            return self.render_answer()
        return httpx2.Response(404, json=error_body("not found", "not_found"))

    def _consent(self) -> dict[str, Any]:
        return consent_body(required=not self.accepted, accepted=POLICY if self.accepted else None)
