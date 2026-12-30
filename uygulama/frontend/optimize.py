"""The answer of ``POST /api/v1/match/optimize``, read into plain values the page can show.

Like ``frontend.match`` it keeps only what the page needs and checks each value: a field of the
wrong type is a ``bad_response``, never a crash in the middle of drawing. It also holds the one
piece of logic of the results screen, the comparison of the original CV with the optimized one.

The two CVs are only ever read: the comparison builds new values and changes neither.
"""

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from itertools import zip_longest
from typing import Any

from frontend.match import UnexpectedAnswer

STATUSES = ("optimized", "unchanged", "fallback")
LETTER_STATUSES = ("generated", "fallback", "unavailable")


@dataclass(frozen=True)
class Uplift:
    original_score: int
    optimized_score: int
    delta: int
    message: str
    surfaced_skills: tuple[str, ...]
    stuffing_detected: bool


@dataclass(frozen=True)
class Letter:
    status: str
    text: str | None
    warning: str | None


@dataclass(frozen=True)
class OptimizeResult:
    status: str
    warning: str | None
    cv: dict[str, Any]
    uplift: Uplift | None
    letter: Letter | None
    baseline_score: int
    fallback_items: int = 0  # items that went back to the original text (S7-2)
    fallback_where: tuple[str, ...] = ()  # which ones: "summary", "work_experience[1]..." (S8-3)


def _object(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise UnexpectedAnswer
    return value


MAX_PLACES = 200
_PLACE = re.compile(
    r"^(summary|work_experience\[\d{1,3}\](\.bullet_points\[\d{1,3}\])?|[a-z_]{1,30}(\[\d{1,3}\])?)$"
)


def _places(value: object) -> tuple[str, ...]:
    """The places that went back to the original, as the backend names them; junk is dropped."""
    if not isinstance(value, list):
        return ()
    return tuple(
        item for item in value[:MAX_PLACES] if isinstance(item, str) and _PLACE.match(item)
    )


def _score(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
        raise UnexpectedAnswer
    return value


def _text(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise UnexpectedAnswer
    return value


def _maybe_text(value: object) -> str | None:
    return None if value is None else _text(value)


def _count(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise UnexpectedAnswer
    return value


def _texts(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise UnexpectedAnswer
    return tuple(value)


def _uplift(raw: object) -> Uplift:
    body = _object(raw)
    original = _score(body.get("original_score"))
    optimized = _score(body.get("optimized_score"))
    delta = body.get("delta")
    if isinstance(delta, bool) or not isinstance(delta, int) or delta != optimized - original:
        raise UnexpectedAnswer
    stuffing = _object(body.get("stuffing"))
    detected = stuffing.get("detected")
    if not isinstance(detected, bool):
        raise UnexpectedAnswer
    return Uplift(
        original_score=original,
        optimized_score=optimized,
        delta=delta,
        message=_text(body.get("message")),
        surfaced_skills=_texts(body.get("surfaced_skills")),
        stuffing_detected=detected,
    )


def _letter(raw: object) -> Letter:
    body = _object(raw)
    status = body.get("status")
    if status not in LETTER_STATUSES:
        raise UnexpectedAnswer
    letter = body.get("letter")
    text = None if letter is None else _text(_object(letter).get("content"))
    if (status == "unavailable") != (text is None):
        raise UnexpectedAnswer
    return Letter(status=status, text=text, warning=_maybe_text(body.get("warning")))


def parse_optimize_result(body: object) -> OptimizeResult:
    """Read an ``OptimizeResponse``. Raises ``UnexpectedAnswer`` when it is not one."""
    outcome = _object(_object(body).get("outcome"))
    tailoring = _object(outcome.get("tailoring"))
    status = tailoring.get("status")
    if status not in STATUSES:
        raise UnexpectedAnswer
    raw_uplift = outcome.get("uplift")
    if (status == "optimized") != (raw_uplift is not None):
        raise UnexpectedAnswer
    raw_letter = outcome.get("cover_letter")
    return OptimizeResult(
        status=status,
        warning=_maybe_text(tailoring.get("warning")),
        cv=_object(outcome.get("cv")),
        uplift=None if raw_uplift is None else _uplift(raw_uplift),
        letter=None if raw_letter is None else _letter(raw_letter),
        baseline_score=_score(_object(outcome.get("baseline")).get("score")),
        fallback_items=_count(tailoring.get("fallback_items", 0)),
        fallback_where=_places(tailoring.get("fallback_where")),
    )


# === the comparison of the two CVs ====================================================


@dataclass(frozen=True)
class PositionDiff:
    """One entry of the CV (a position, a project, a role), as it was and as it is now.

    ``detail`` is the line under the title (role, dates); it is the same on both sides because the
    optimization never changes it.
    """

    title: str
    before: tuple[str, ...]
    after: tuple[str, ...]
    detail: str = ""

    @property
    def changed(self) -> bool:
        return self.before != self.after


@dataclass(frozen=True)
class Comparison:
    summary_before: str | None
    summary_after: str | None
    positions: tuple[PositionDiff, ...]
    projects: tuple[PositionDiff, ...] = ()
    leadership: tuple[PositionDiff, ...] = ()
    skills_before: tuple[str, ...] = ()
    skills_after: tuple[str, ...] = ()
    references: int = 0  # printed exactly as written: only counted, never compared

    @property
    def summary_changed(self) -> bool:
        return self.summary_before != self.summary_after

    @property
    def skills_changed(self) -> bool:
        return self.skills_before != self.skills_after

    @property
    def anything_changed(self) -> bool:
        return (
            self.summary_changed
            or self.skills_changed
            or any(p.changed for p in (*self.positions, *self.projects, *self.leadership))
        )


def _strings(items: object) -> tuple[str, ...]:
    if not isinstance(items, list):
        return ()
    return tuple(item.strip() for item in items if isinstance(item, str) and item.strip())


def _bullets(entry: object) -> tuple[str, ...]:
    if not isinstance(entry, Mapping):
        return ()
    return _strings(entry.get("bullet_points"))


def _project_lines(entry: object) -> tuple[str, ...]:
    """A project's description (if any) and its bullet points."""
    if not isinstance(entry, Mapping):
        return ()
    description = entry.get("description")
    head = (description.strip(),) if isinstance(description, str) and description.strip() else ()
    return (*head, *_bullets(entry))


def _field(entry: object, key: str) -> str:
    value = entry.get(key) if isinstance(entry, Mapping) else None
    return value.strip() if isinstance(value, str) else ""


def _joined(parts: list[str], separator: str) -> str:
    return separator.join(part for part in parts if part)


def _dates(entry: object) -> str:
    """``start – end``; a lone start ends with a dash, a lone end is bare (as in the PDF)."""
    start, end = _field(entry, "start_date"), _field(entry, "end_date")
    if start and end:
        return f"{start} – {end}"
    return f"{start} –" if start else end


def _first(entries: tuple[object, ...], make: Callable[[object], str], default: str) -> str:
    for entry in entries:
        text = make(entry)
        if text:
            return text
    return default


def _position_title(*entries: object) -> str:
    return _first(
        entries,
        lambda e: _joined([_field(e, "job_title"), _field(e, "company")], " at "),
        "Position",
    )


def _project_title(*entries: object) -> str:
    return _first(entries, lambda e: _field(e, "name"), "Project")


def _project_detail(*entries: object) -> str:
    return _first(
        entries,
        lambda e: _joined(
            [
                _joined([_field(e, "role"), _field(e, "organization_or_supervisor")], ", "),
                _dates(e),
            ],
            " | ",
        ),
        "",
    )


def _role_title(*entries: object) -> str:
    return _first(
        entries,
        lambda e: _joined([_field(e, "role"), _field(e, "organization")], " at "),
        "Role",
    )


def _summary(cv: Mapping[str, Any]) -> str | None:
    value = cv.get("summary")
    return value.strip() or None if isinstance(value, str) else None


def _entries(cv: Mapping[str, Any], key: str) -> list[object]:
    value = cv.get(key)
    return list(value) if isinstance(value, list) else []


def _skill_lines(cv: Mapping[str, Any]) -> tuple[str, ...]:
    """The skills as they are shown: by group when there are groups, else flat; then soft skills."""
    skills = cv.get("skills")
    if not isinstance(skills, Mapping):
        return ()
    lines: list[str] = []
    confirmed = {name.casefold() for name in _strings(skills.get("user_attested"))}

    def shown(names: Iterable[str]) -> str:
        return ", ".join(
            f"{name} (confirmed by you)" if name.casefold() in confirmed else name for name in names
        )

    groups = skills.get("categories")
    if isinstance(groups, list) and groups:
        grouped: set[str] = set()
        for group in groups:
            names = _strings(group.get("skills")) if isinstance(group, Mapping) else ()
            grouped.update(name.casefold() for name in names)
            lines.append(_joined([_field(group, "name"), shown(names)], ": "))
        rest = [t for t in _strings(skills.get("technical_skills")) if t.casefold() not in grouped]
        if rest:
            lines.append("Other: " + shown(rest))
    else:
        technical = _strings(skills.get("technical_skills"))
        if technical:
            lines.append("Technical skills: " + shown(technical))
    soft = _strings(skills.get("soft_skills"))
    if soft:
        lines.append("Soft skills: " + ", ".join(soft))
    return tuple(lines)


def _diffs(
    original: Mapping[str, Any],
    optimized: Mapping[str, Any],
    key: str,
    title: Callable[..., str],
    lines: Callable[[object], tuple[str, ...]],
    detail: Callable[..., str],
) -> tuple[PositionDiff, ...]:
    pairs = zip_longest(_entries(original, key), _entries(optimized, key))
    return tuple(
        PositionDiff(title(after, before), lines(before), lines(after), detail(before, after))
        for before, after in pairs
    )


def _date_detail(*entries: object) -> str:
    return _first(entries, _dates, "")


def compare_cvs(original: Mapping[str, Any], optimized: Mapping[str, Any]) -> Comparison:
    """The summary, the skills and every entry's text, before and after. Changes neither CV.

    Entries are paired by their place in the list: the backend keeps every entry, once, in the
    original order. An entry that has no partner on one side shows an empty side. References are
    third-party data that is never rewritten, so they are only counted.
    """
    return Comparison(
        summary_before=_summary(original),
        summary_after=_summary(optimized),
        positions=_diffs(
            original, optimized, "work_experience", _position_title, _bullets, _date_detail
        ),
        projects=_diffs(
            original, optimized, "projects", _project_title, _project_lines, _project_detail
        ),
        leadership=_diffs(
            original,
            optimized,
            "leadership_and_volunteering",
            _role_title,
            _bullets,
            _date_detail,
        ),
        skills_before=_skill_lines(original),
        skills_after=_skill_lines(optimized),
        references=len(_entries(optimized, "references")),
    )
