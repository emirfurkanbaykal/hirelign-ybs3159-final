"""Pure builders of the CRM events (F5, spec section 4). No database, no network, no logging.

Nothing here carries raw text: no posting, no CV, no evidence line, no closest skill. The only
personal detail the CRM gets is the name on the saved CV (Emir, 22.12.2026; ``crm_name``).
"""

import re
import unicodedata
import uuid
from collections.abc import Mapping
from datetime import datetime, timezone
from types import MappingProxyType
from typing import Any, Final

from app.core.usage import AnalysisSummary as AnalysisSummary  # re-exported
from app.schemas.mine import AnalyzeMineResponse
from app.services.match.domain import registrable_domain
from app.services.skills.dictionary import SkillDictionary

MAX_CRM_SKILLS: Final = 80
MAX_CRM_NAME_CHARS: Final = 80  # CRM v6 maxLength of ``name``
MAX_CRM_SKILL_CHARS: Final = 120
MAX_CRM_TITLE_CHARS: Final = 120
MAX_CRM_SOURCE_CHARS: Final = 60  # CRM v6 maxLength of ``source``
MAX_CRM_SKILL_NAME: Final = 60  # CRM v6 ``forms.py``: ``[\w #+./&-]{1,60}``
_OUTSIDE_SKILL_PATTERN: Final = re.compile(r"[^\w #+./&-]")

CRM_KINDS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "match_analyze": "analysis",
        "cv_parse": "cv",
        "match_optimize": "opt",
        "interview_questions": "interview",
        "interview_feedback": "feedback",
    }
)


def crm_name(user_id: uuid.UUID, full_name: str | None = None) -> str:
    """The name the CRM shows: the one on the saved CV, else ``Aday-`` and a piece of the id."""
    name = " ".join((full_name or "").split())[:MAX_CRM_NAME_CHARS].strip()
    return name or "Aday-" + str(user_id)[:8]


def crm_source(source_domain: str) -> str | None:
    """The main domain, ``web``, or nothing (an address says nothing)."""
    chosen = registrable_domain(source_domain)
    if (
        chosen == "unknown"
        or not chosen
        or len(chosen) > MAX_CRM_SOURCE_CHARS
        or any(mark in chosen for mark in "/:?@")
    ):
        return None
    return chosen


def activity_event_id(user_id: uuid.UUID, usage_log_id: int) -> str:
    """One id per usage log, stable even if the database is reset."""
    # CRM v6 allows only [a-zA-Z0-9_-]{1,80} (E129).
    return f"{user_id}_{usage_log_id}"


def _crm_form(text: str) -> str:
    """Lower case without a stray combining dot, only characters the CRM pattern takes."""
    lowered = unicodedata.normalize("NFC", text.replace("\u0130", "i")).casefold()
    clean = _OUTSIDE_SKILL_PATTERN.sub(" ", unicodedata.normalize("NFC", lowered))
    return " ".join(clean.split())[:MAX_CRM_SKILL_NAME].strip()


def crm_skill(name: str) -> str:
    """One skill name, one form the CRM takes (CRM v6 pattern, <= 60 characters; ``""`` if none).

    The standard name if the dictionary knows it, else lower case. Characters outside the CRM
    pattern (brackets, commas) become spaces.
    """
    squeezed = " ".join(name.split())
    entry = SkillDictionary.bundled().lookup(squeezed)
    return _crm_form(entry.canonical if entry is not None else squeezed)


def summarize(answer: AnalyzeMineResponse) -> AnalysisSummary:
    """Score, title, skills asked and skills not met (near misses count as not met, E11)."""
    required: list[str] = []
    missing: list[str] = []
    seen: set[str] = set()
    for item in answer.requirements:
        if item.type not in {"skill", "options"}:
            continue
        name = crm_skill(item.requirement)
        if (
            not name
            or len(item.requirement) > MAX_CRM_SKILL_CHARS
            or name in seen
        ):
            continue
        if len(required) >= MAX_CRM_SKILLS:
            break
        seen.add(name)
        required.append(name)
        if item.status != "matched":
            missing.append(name)
    title = (answer.job.title or "").strip()
    return AnalysisSummary(
        score=answer.score,
        target_position=title[:MAX_CRM_TITLE_CHARS] or None,
        required=tuple(required),
        missing=tuple(missing),
    )


def utc_seconds(moment: datetime) -> str:
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("occurred_at must carry a time zone")
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def activity_body(
    *,
    event_id: str,
    kind: str,
    success: bool,
    ms: int,
    tokens: int,
    source: str | None,
    summary: AnalysisSummary | None,
    occurred_at: datetime,
    send_occurred_at: bool,
) -> dict[str, Any]:
    """The frozen body of an activity event (the candidate id is added by the sender).

    ``occurred_at`` goes in only with ``send_occurred_at``: CRM v6 still refuses the field (422),
    so the setting stays off until the CRM revision that takes it (C6, E129).
    """
    made: dict[str, Any] = {
        "event_id": event_id,
        "kind": kind,
        "success": success,
        "trigger": "manual",
        "ms": ms,
        "tokens": tokens,
    }
    if source is not None:
        made["source"] = source
    # No error code: CRM v6 forbids extra fields and marks a failure from ``success`` (E129).
    if success and kind == "analysis" and summary is not None:
        made["score"] = float(summary.score)  # CRM v6 takes a strict float (E129)
        if summary.target_position is not None:
            made["target_position"] = summary.target_position
        made["required"] = list(summary.required)
        made["missing"] = list(summary.missing)
    if send_occurred_at:
        made["occurred_at"] = utc_seconds(occurred_at)
    return made


# CRM v6 takes the career statement as one of its five labels (``State.state``, E129).
CRM_CAREER_STATES: Mapping[str, str] = MappingProxyType(
    {
        "seeking": "İş arıyorum",
        "applied": "Başvurdum",
        "interviewing": "Mülakattayım",
        "hired": "İş buldum",
        "paused": "Ara verdim",
    }
)


def career_body(status: str | None) -> dict[str, str] | None:
    """The frozen body of a career event, or ``None`` when the CRM has no value for it.

    Taking the statement back (``None``) has no CRM v6 label, so no event is written; the CRM
    keeps the last statement (teammate note N5, E129).
    """
    if status is None:
        return None
    return {"state": CRM_CAREER_STATES[status]}
