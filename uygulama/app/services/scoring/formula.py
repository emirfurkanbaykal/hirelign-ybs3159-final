"""The scoring formula: plain arithmetic on the matches of S2-4. No model, no randomness, no I/O.

Given which mandatory and preferred requirements the CV meets, the score is:

1. **Skill coverage** (0-100). ``mandatory_weight`` (80%) of the score is the share of mandatory
   skills met, ``preferred_weight`` (20%) the share of preferred skills met. If the posting lists
   only one kind, that kind is the whole score. A requirement that is met counts 1. A near miss
   (similar, but under the matching threshold) counts part of 1: 0 at ``partial_credit_floor``,
   growing to ``partial_credit_max`` (0.5) just under the threshold. It is still *missing*
   (listed as a gap, held under the ceiling), but it no longer weighs like a total absence.
2. **Critical penalty.** Every missing mandatory skill costs ``critical_penalty`` points (10)
   *on top of* the share it takes from the coverage; a near miss costs the part it did not
   earn. One missing critical skill therefore moves a candidate who is otherwise perfect from
   the green band into the yellow one. The penalty stops at ``critical_penalty_max`` (30, three
   missing skills): without a limit, a candidate who meets half of the mandatory skills was
   brought to 0 by the penalty alone, and one answer of the model that went the other way (a
   skill judged met in one run, missing in the next) moved a score from about 40 to 0. With the
   limit a missing skill still costs 10 points each, up to three, and then only the share it
   takes from the coverage: no single answer moves the score by more than that share plus 10, and
   a score reaches 0 only when the coverage itself is 30 or less.
   A missing *preferred* skill may cost ``preferred_penalty`` points in the same way, up to
   ``preferred_penalty_max``. Both are 0 here, so nothing; the settings give the values in use.
3. **Experience multiplier.** If the posting states a minimum number of years, the score is
   multiplied by ``floor + (1 - floor) * min(1, years found / years required)``. With
   enough years it is 1.0; with none it is ``experience_floor`` (0.45). If the years cannot be
   checked (no readable job dates), the score is left alone.
4. **Ceiling.** While any mandatory skill is missing, the score cannot exceed
   ``critical_gap_ceiling`` (79: one below ``APPROVED_THRESHOLD``): a missing critical skill is
   never a "great match", however long the list of mandatory skills was.
5. **Cap.** If *no* mandatory skill is met (near misses do not count as met), the score cannot
   exceed ``no_mandatory_cap`` (20), however many preferred skills the candidate has.
6. The result is rounded half up to a whole number from 0 to 100.

A requirement counts as met exactly when S2-4 said ``matched`` (by name, by embeddings, or by the
verified judge of S6-3). A near miss is not met; it is reported as the closest item so a human
can look at it.

The rationale text is built from the same numbers, so it can never disagree with the score.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from app.core.config import APPROVED_THRESHOLD
from app.core.scoring import Language, NoScorableRequirementsError
from app.schemas.matching import RequirementMatch
from app.schemas.scoring import ExperienceCheck, GapType, ScoreBreakdown, ScoringResult, SkillGap
from app.schemas.skill import LANGUAGE_CANONICAL_PREFIX
from app.services.scoring.experience import ExperienceEstimate
from app.services.scoring.rationale import build_rationale


@dataclass(frozen=True, slots=True)
class ScoringConfig:
    """The numbers of the formula (see the module docstring).

    Raises:
        ValueError: A value is out of range, or the mandatory weight is not larger than the
            preferred weight.
    """

    mandatory_weight: float = 0.8
    preferred_weight: float = 0.2
    critical_penalty: float = 10.0
    no_mandatory_cap: float = 20.0
    critical_gap_ceiling: float = float(APPROVED_THRESHOLD - 1)  # just under the green band
    experience_floor: float = 0.45
    # Part credit for a requirement that is similar to a CV skill but under the threshold. The
    # threshold is the one the matcher used (``SEMANTIC_MATCH_THRESHOLD``).
    match_threshold: float = 0.85
    partial_credit_floor: float = 0.65
    partial_credit_max: float = 0.5
    critical_penalty_max: float = 30.0  # the most the penalty takes in all (S8-1)
    # The same for missing preferred skills (22 December 2026, asked for by the product owner).
    preferred_penalty: float = 0.0
    preferred_penalty_max: float = 0.0

    def __post_init__(self) -> None:
        if not (self.mandatory_weight > self.preferred_weight > 0):
            raise ValueError("the mandatory weight must be larger than the preferred weight")
        if abs(self.mandatory_weight + self.preferred_weight - 1.0) > 1e-9:
            raise ValueError("the two weights must add up to 1")
        if self.critical_penalty < 0:
            raise ValueError("the critical penalty must not be negative")
        if self.critical_penalty_max < self.critical_penalty:
            raise ValueError("the largest critical penalty must not be below one penalty")
        if not 0 <= self.preferred_penalty <= self.preferred_penalty_max:
            raise ValueError("the preferred penalty must be from 0 to its largest value")
        if not 0 <= self.no_mandatory_cap <= 100:
            raise ValueError("the cap must be between 0 and 100")
        if not 0 <= self.critical_gap_ceiling <= 100:
            raise ValueError("the ceiling must be between 0 and 100")
        if not 0 <= self.experience_floor <= 1:
            raise ValueError("the experience floor must be between 0 and 1")
        if not 0 <= self.partial_credit_max < 1:
            raise ValueError("the partial credit must be at least 0 and below 1")
        if not 0 <= self.match_threshold <= 1:
            raise ValueError("the match threshold must be between 0 and 1")
        if (
            self.partial_credit_max > 0
            and not 0 <= self.partial_credit_floor < self.match_threshold
        ):
            raise ValueError("the partial credit floor must be below the match threshold")


DEFAULT_CONFIG = ScoringConfig()


def round_half_up(value: float) -> int:
    """Round to the nearest whole number, halves upward (74.5 gives 75; ``round`` gives 74)."""
    return int(math.floor(value + 0.5))


def experience_multiplier(
    required_years: int | None, experience: ExperienceEstimate, floor: float
) -> ExperienceCheck:
    """How the years of experience change the score (1.0 = not at all)."""
    if not required_years:
        return ExperienceCheck(
            required_years=required_years, found_years=None, verified=True, multiplier=1.0
        )
    if not experience.verifiable:
        return ExperienceCheck(
            required_years=required_years, found_years=None, verified=False, multiplier=1.0
        )
    ratio = min(1.0, experience.years / required_years)
    return ExperienceCheck(
        required_years=required_years,
        found_years=round(experience.years, 2),
        verified=True,
        multiplier=round(floor + (1.0 - floor) * ratio, 6),
    )


def requirement_credit(match: RequirementMatch, config: ScoringConfig) -> float:
    """How much of a requirement the CV earns: 1 if met, part of 1 for a near miss, else 0."""
    if match.status == "matched":
        return 1.0
    if config.partial_credit_max <= 0 or match.similarity < config.partial_credit_floor:
        return 0.0
    span = config.match_threshold - config.partial_credit_floor
    share = min(1.0, (match.similarity - config.partial_credit_floor) / span)
    return round(config.partial_credit_max * share, 6)


def _tally(matches: Sequence[RequirementMatch], config: ScoringConfig) -> tuple[int, int, float]:
    """(met, total, credit): credit counts a met requirement as 1 and a near miss as part of 1."""
    met = sum(match.status == "matched" for match in matches)
    return met, len(matches), sum(requirement_credit(match, config) for match in matches)


_GAP_TYPES: tuple[tuple[str, GapType], ...] = (
    (LANGUAGE_CANONICAL_PREFIX, "language"),
    ("options:", "options"),
    ("field_of_study:", "field_of_study"),
)


def gap_type(canonical: str) -> GapType:
    """What a missing requirement is: a skill, a spoken language, a group of options or a field."""
    for prefix, kind in _GAP_TYPES:
        if canonical.startswith(prefix):
            return kind
    return "skill"


def score_matches(
    mandatory: Sequence[RequirementMatch],
    preferred: Sequence[RequirementMatch],
    *,
    required_years: int | None,
    experience: ExperienceEstimate,
    config: ScoringConfig = DEFAULT_CONFIG,
    language: Language = "tr",
) -> ScoringResult:
    """Calculate the score from the matches (see the module docstring).

    Raises:
        NoScorableRequirementsError: There is neither a mandatory nor a preferred requirement.
    """
    met_mandatory, total_mandatory, credit_mandatory = _tally(mandatory, config)
    met_preferred, total_preferred, credit_preferred = _tally(preferred, config)
    if total_mandatory == 0 and total_preferred == 0:
        raise NoScorableRequirementsError(
            "The posting lists no mandatory or preferred skills to compare the CV with."
        )

    if total_mandatory and total_preferred:
        coverage = config.mandatory_weight * credit_mandatory / total_mandatory
        coverage += config.preferred_weight * credit_preferred / total_preferred
    elif total_mandatory:
        coverage = credit_mandatory / total_mandatory
    else:
        coverage = credit_preferred / total_preferred
    skill_score = 100.0 * coverage

    missing_mandatory = total_mandatory - met_mandatory
    # A near miss costs only the part of the requirement it did not earn.
    penalty = min(
        config.critical_penalty_max,
        config.critical_penalty * (missing_mandatory - (credit_mandatory - met_mandatory)),
    )
    preferred_penalty = min(
        config.preferred_penalty_max,
        config.preferred_penalty * (total_preferred - credit_preferred),
    )
    experience_check = experience_multiplier(required_years, experience, config.experience_floor)

    raw = max(0.0, skill_score - penalty - preferred_penalty) * experience_check.multiplier
    ceiling_applied = missing_mandatory > 0 and raw > config.critical_gap_ceiling
    if ceiling_applied:
        raw = config.critical_gap_ceiling
    cap_applied = total_mandatory > 0 and met_mandatory == 0 and raw > config.no_mandatory_cap
    if cap_applied:
        raw = config.no_mandatory_cap
    raw = min(100.0, raw)

    gaps = [
        SkillGap(
            requirement=match.requirement.original,
            kind=kind,
            closest=match.candidate.original if match.candidate else None,
            similarity=match.similarity,
            type=gap_type(match.requirement.canonical),
        )
        for kind, matches in (("mandatory", mandatory), ("preferred", preferred))
        for match in matches
        if match.status == "missing"
    ]
    breakdown = ScoreBreakdown(
        mandatory_total=total_mandatory,
        mandatory_met=met_mandatory,
        preferred_total=total_preferred,
        preferred_met=met_preferred,
        skill_score=round(skill_score, 4),
        critical_penalty=round(penalty, 4),
        preferred_penalty=round(preferred_penalty, 4),
        partial_credit=round(
            (credit_mandatory - met_mandatory) + (credit_preferred - met_preferred), 4
        ),
        judge_matched=sum(match.method == "judge" for match in (*mandatory, *preferred)),
        experience=experience_check,
        ceiling_applied=ceiling_applied,
        cap_applied=cap_applied,
        raw_score=round(raw, 4),
        gaps=gaps,
    )
    score = max(0, min(100, round_half_up(raw)))
    missing_critical = [gap.requirement for gap in gaps if gap.kind == "mandatory"]
    improvable = [gap.requirement for gap in gaps if gap.kind == "preferred"]
    return ScoringResult(
        score=score,
        missing_critical_skills=missing_critical,
        improvable_points=improvable,
        rationale=build_rationale(score, breakdown, missing_critical, improvable, config, language),
        breakdown=breakdown,
    )
