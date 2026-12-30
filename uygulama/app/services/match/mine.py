"""The answer of analyze-mine, built from the scoring (F2, E10, E11, E32, E33).

Nothing here scores: the points come from the group's formula, the losses from
:mod:`app.services.scoring.loss`. This module labels each requirement (matched, near miss,
level unknown, missing), finds the evidence line in the candidate's own bank and sorts the list.
No model, no network; nothing is logged.
"""

from collections.abc import Sequence
from typing import Final

from app.core.config import APPROVED_THRESHOLD, LOCKED_THRESHOLD
from app.core.text import fold
from app.schemas.evidence import EvidenceRow
from app.schemas.job_posting import JobPosting
from app.schemas.matching import RequirementMatch
from app.schemas.mine import (
    MAX_MINE_TEXT_CHARS,
    MAX_MINE_TEXTS,
    MAX_TITLE_CHARS,
    AnalyzeMineResponse,
    Band,
    MineExperience,
    MineJob,
    MineRequirement,
    RequirementStatus,
)
from app.schemas.scoring import GapType
from app.services.job_posting.grounding import TextIndex, is_stated
from app.services.scoring.formula import gap_type
from app.services.scoring.loss import experience_loss, requirement_losses
from app.services.scoring.service import ScoredMatches
from app.services.skills.dictionary import SkillDictionary
from app.services.skills.practice import written_but_not_listed

DEFAULT_FLOOR: Final = 0.65  # Settings.partial_credit_floor (for requirement_status alone)
DEFAULT_THRESHOLD: Final = 0.85  # Settings.semantic_match_threshold
LEVEL_UNKNOWN_SUFFIX: Final = ":unknown"  # the CV lists the language, no readable level


_SKILL_SECTIONS: Final = frozenset({"skill", "technology", "soft_skill"})
_HOME_SECTIONS: Final[dict[str, frozenset[str]]] = {
    "field_of_study": frozenset({"education", "education_highlight"}),
    "language": frozenset({"language"}),
}  # where the evidence of each kind of requirement is looked for first


def _short_title(title: str | None) -> str | None:
    """The title as the answer holds it: at most ``MAX_TITLE_CHARS``, cut between words."""
    text = " ".join((title or "").split())
    if len(text) <= MAX_TITLE_CHARS:
        return text or None
    cut = text[:MAX_TITLE_CHARS]
    if text[MAX_TITLE_CHARS] != " ":
        cut = cut.rpartition(" ")[0] or cut
    return cut.rstrip() or None


def _short_text(item: str) -> str:
    """One line as the answer holds it: cut between words and marked with an ellipsis."""
    text = " ".join(item.split())
    if len(text) <= MAX_MINE_TEXT_CHARS:
        return text
    room = MAX_MINE_TEXT_CHARS - 1
    cut = text[:room]
    if text[room] != " ":
        cut = cut.rpartition(" ")[0] or cut
    return cut.rstrip() + "…"


def _all_texts(items: Sequence[str]) -> list[str]:
    """Non-blank lines, each cut to its length."""
    return [line for line in map(_short_text, items) if line]


def _texts(items: Sequence[str]) -> list[str]:
    """Lines for the answer: blanks dropped, cut to its length, at most ``MAX_MINE_TEXTS``."""
    return _all_texts(items)[:MAX_MINE_TEXTS]


def _more(items: Sequence[str]) -> int:
    """How many non-blank lines ``_texts`` cut off: never dropped silently (E100)."""
    return max(0, len(_all_texts(items)) - MAX_MINE_TEXTS)


class EvidenceLineNotFoundError(LookupError):
    """A matched requirement without a candidate: the answer is refused, not left blank."""


def band_of(
    score: int, *, locked: int = LOCKED_THRESHOLD, approved: int = APPROVED_THRESHOLD
) -> Band:
    """The traffic light of a score: red below ``locked``, green from ``approved`` up."""
    if score < locked:
        return "red"
    return "yellow" if score < approved else "green"


def requirement_status(
    match: RequirementMatch,
    type_: GapType | str,
    *,
    floor: float = DEFAULT_FLOOR,
    threshold: float = DEFAULT_THRESHOLD,
) -> RequirementStatus:
    """The label of one requirement (E11, E33).

    A near miss is a skill or a group of options the CV has something similar to
    (``floor`` <= similarity < ``threshold``). A spoken language the CV lists without a level
    the posting asks for is ``level_unknown``: never a near miss.
    """
    if match.status == "matched":
        return "matched"
    if match.candidate is None:
        return "missing"
    if type_ == "language":
        unknown = match.candidate.canonical.endswith(LEVEL_UNKNOWN_SUFFIX)
        return "level_unknown" if unknown else "missing"
    if type_ in {"skill", "options"} and floor <= match.similarity < threshold:
        return "near_miss"
    return "missing"


def evidence_line(match: RequirementMatch, rows: Sequence[EvidenceRow]) -> str:
    """The evidence text of the first CV row that carries the matched candidate.

    A skill the person added by hand, or one whose row the privacy filter left out, has no row:
    its own name in the CV is then the evidence.

    Raises:
        EvidenceLineNotFoundError: The match has no candidate.
    """
    if match.candidate is None:
        raise EvidenceLineNotFoundError("a matched requirement without a candidate")
    wanted = fold(match.candidate.original)
    home = _HOME_SECTIONS.get(gap_type(match.requirement.canonical), _SKILL_SECTIONS)
    rows = sorted(rows, key=lambda row: row.section not in home)  # stable: bank order inside
    for row in rows:
        if fold(row.label) == wanted or fold(row.evidence) == wanted:
            return row.evidence
    for row in rows:
        if is_stated(match.candidate.original, TextIndex(row.evidence)):
            return row.evidence
    return match.candidate.original


def build_mine_response(
    scored: ScoredMatches,
    rows: Sequence[EvidenceRow],
    *,
    title: str | None,
    posting: JobPosting,
    evidence_version: str,
    floor: float | None = None,
    threshold: float | None = None,
    locked: int = LOCKED_THRESHOLD,
    approved: int = APPROVED_THRESHOLD,
    cache_hit: bool = False,
    written: Sequence[str] = (),
) -> AnalyzeMineResponse:
    """The whole answer: the score, the requirements still open (the mandatory ones
    first, then by what they cost) and the met ones, the years.

    ``floor`` and ``threshold`` default to the numbers the score was made with. ``written`` holds
    the sentences of the CV: a missing skill they name has itself as ``closest``, so the report can
    say "written in your CV, not in your skill list" instead of "no evidence".
    """
    dictionary = SkillDictionary.bundled()

    def closest(match: RequirementMatch, status: RequirementStatus) -> str | None:
        name = match.requirement.original
        if status == "missing" and gap_type(match.requirement.canonical) in {"skill", "options"}:
            options = name.split(" / ")
            if any(written_but_not_listed(option, written, dictionary) for option in options):
                return name
        return match.candidate.original if match.candidate and status != "matched" else None

    floor = scored.config.partial_credit_floor if floor is None else floor
    threshold = scored.config.match_threshold if threshold is None else threshold
    mandatory_losses, preferred_losses = requirement_losses(
        scored.mandatory,
        scored.preferred,
        required_years=scored.required_years,
        experience=scored.experience,
        config=scored.config,
        language=scored.language,
    )
    entries = [
        ("mandatory", match, loss)
        for match, loss in zip(scored.mandatory, mandatory_losses, strict=True)
    ] + [
        ("preferred", match, loss)
        for match, loss in zip(scored.preferred, preferred_losses, strict=True)
    ]
    items: list[MineRequirement] = []
    for kind, match, loss in entries:
        type_ = gap_type(match.requirement.canonical)
        status = requirement_status(match, type_, floor=floor, threshold=threshold)
        matched = status == "matched"
        items.append(
            MineRequirement(
                requirement=match.requirement.original,
                kind=kind,
                type=type_,
                status=status,
                closest=closest(match, status),
                similarity=match.similarity,
                evidence=evidence_line(match, rows) if matched else None,
                loss=0 if matched else loss,
            )
        )
    position = {id(item): index for index, item in enumerate(items)}
    open_items = sorted(
        (item for item in items if item.status != "matched"),
        key=lambda item: (item.kind != "mandatory", -item.loss, position[id(item)]),
    )
    met_items = [item for item in items if item.status == "matched"]
    check = scored.result.breakdown.experience
    return AnalyzeMineResponse(
        schema_version=2,
        score=scored.result.score,
        band=band_of(scored.result.score, locked=locked, approved=approved),
        job=MineJob(title=_short_title(title)),
        posting=posting,
        requirements=[*open_items, *met_items],
        experience=MineExperience(
            required_years=check.required_years,
            found_years=check.found_years,
            verified=check.verified,
            multiplier=check.multiplier,
            loss=experience_loss(
                scored.mandatory,
                scored.preferred,
                required_years=scored.required_years,
                experience=scored.experience,
                config=scored.config,
                language=scored.language,
            ),
        ),
        evidence_version=evidence_version,
        cache_hit=cache_hit,
        unscored_requirements=_texts(scored.unscored),
        not_counted=_texts(scored.not_counted),
        unscored_more_count=_more(scored.unscored),
        not_counted_more_count=_more(scored.not_counted),
    )
