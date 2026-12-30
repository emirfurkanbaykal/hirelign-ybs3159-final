"""The answer of ``POST /api/v1/match/analyze``, read into plain values the page can show.

Only what the page needs is kept, and each value is checked: a field of the wrong type is a
``bad_response`` (the backend and the page disagree), never a crash in the middle of drawing. The
posting as the backend read it (``job``) is kept whole, for the next step (the optimization takes it
back as it is).
"""

from dataclasses import dataclass
from typing import Any

from frontend.traffic import BANDS


class UnexpectedAnswer(ValueError):
    """The answer is not what the API promises."""


@dataclass(frozen=True)
class Gap:
    requirement: str
    kind: str
    closest: str | None
    similarity: float
    type: str = "skill"  # "skill", or "language" for a spoken-language requirement


@dataclass(frozen=True)
class Experience:
    required_years: int | None
    found_years: float | None
    verified: bool
    multiplier: float


@dataclass(frozen=True)
class Breakdown:
    mandatory_total: int
    mandatory_met: int
    preferred_total: int
    preferred_met: int
    experience: Experience | None
    ceiling_applied: bool
    cap_applied: bool
    gaps: tuple[Gap, ...]


@dataclass(frozen=True)
class MatchResult:
    score: int
    color_code: str
    user_message: str
    rationale: str
    missing_critical_skills: tuple[str, ...]
    improvable_points: tuple[str, ...]
    optimization_allowed: bool
    job: dict[str, Any]
    breakdown: Breakdown | None


def _object(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise UnexpectedAnswer
    return value


def _text(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise UnexpectedAnswer
    return value


def _int(value: object, *, low: int = 0, high: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < low:
        raise UnexpectedAnswer
    if high is not None and value > high:
        raise UnexpectedAnswer
    return value


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise UnexpectedAnswer
    return float(value)


def _texts(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise UnexpectedAnswer
    return tuple(value)


def _flag(value: object) -> bool:
    if not isinstance(value, bool):
        raise UnexpectedAnswer
    return value


def _optional(value: object, read: Any) -> Any:
    return None if value is None else read(value)


def _gap(raw: object) -> Gap:
    body = _object(raw)
    return Gap(
        requirement=_text(body.get("requirement")),
        kind=_text(body.get("kind")),
        closest=_optional(body.get("closest"), _text),
        similarity=_number(body.get("similarity")),
        type="language" if body.get("type") == "language" else "skill",
    )


def _breakdown(raw: object) -> Breakdown:
    body = _object(raw)
    experience = body.get("experience")
    gaps = body.get("gaps")
    if not isinstance(gaps, list):
        raise UnexpectedAnswer
    parsed_experience = None
    if experience is not None:
        e = _object(experience)
        parsed_experience = Experience(
            required_years=_optional(e.get("required_years"), _int),
            found_years=_optional(e.get("found_years"), _number),
            verified=_flag(e.get("verified")),
            multiplier=_number(e.get("multiplier")),
        )
    return Breakdown(
        mandatory_total=_int(body.get("mandatory_total")),
        mandatory_met=_int(body.get("mandatory_met")),
        preferred_total=_int(body.get("preferred_total")),
        preferred_met=_int(body.get("preferred_met")),
        experience=parsed_experience,
        ceiling_applied=_flag(body.get("ceiling_applied")),
        cap_applied=_flag(body.get("cap_applied")),
        gaps=tuple(_gap(item) for item in gaps),
    )


def parse_match_result(body: object) -> MatchResult:
    """Read an ``AnalyzeResponse``. Raises ``UnexpectedAnswer`` when it is not one.

    The numbers behind the score (``breakdown``) only explain it: if they are in a shape the page
    does not know, the answer is still shown, without the explanation.
    """
    data = _object(body)
    scoring = _object(data.get("scoring"))
    decision = _object(data.get("decision"))
    color = _text(decision.get("color_code"))
    if color not in BANDS:
        raise UnexpectedAnswer
    try:
        breakdown = _optional(scoring.get("breakdown"), _breakdown)
    except UnexpectedAnswer:
        breakdown = None
    return MatchResult(
        score=_int(scoring.get("score"), high=100),
        color_code=color,
        user_message=_text(decision.get("user_message")),
        rationale=_text(scoring.get("rationale")),
        missing_critical_skills=_texts(scoring.get("missing_critical_skills")),
        improvable_points=_texts(scoring.get("improvable_points")),
        optimization_allowed=_flag(data.get("optimization_allowed")),
        job=_object(data.get("job")),
        breakdown=breakdown,
    )
