"""The loss of a missing requirement (M8, E10, E32): plain calls to the formula, nothing else.

Loss = (the score when the requirement counts as met) - (the score now). A requirement that is met
loses 0. The experience loss is the same idea for the years: the score when the years found equal
the years required, minus the score now. No model, network, clock or randomness.
"""

from collections.abc import Sequence

from app.core.phrasing import Language
from app.schemas.matching import RequirementMatch
from app.schemas.scoring import ScoringResult
from app.services.scoring.experience import ExperienceEstimate
from app.services.scoring.formula import DEFAULT_CONFIG, ScoringConfig, score_matches

# Part of the cache key of an analysis: change it when the way a loss is counted changes.
LOSS_VERSION = "loss-1"


def _counted_as_met(match: RequirementMatch) -> RequirementMatch:
    return RequirementMatch(
        requirement=match.requirement,
        candidate=match.requirement,
        similarity=1.0,
        status="matched",
        method="exact",
    )


def requirement_losses(
    mandatory: Sequence[RequirementMatch],
    preferred: Sequence[RequirementMatch],
    *,
    required_years: int | None,
    experience: ExperienceEstimate,
    config: ScoringConfig = DEFAULT_CONFIG,
    language: Language = "tr",
) -> tuple[list[int], list[int]]:
    """The loss of every mandatory and every preferred requirement, in the order given."""

    def score(
        mandatory_group: Sequence[RequirementMatch], preferred_group: Sequence[RequirementMatch]
    ) -> int:
        return score_matches(
            mandatory_group,
            preferred_group,
            required_years=required_years,
            experience=experience,
            config=config,
            language=language,
        ).score

    base = score(mandatory, preferred)

    def losses(group: Sequence[RequirementMatch], is_mandatory: bool) -> list[int]:
        result: list[int] = []
        for index, match in enumerate(group):
            if match.status == "matched":
                result.append(0)
                continue
            flipped = [*group[:index], _counted_as_met(match), *group[index + 1 :]]
            flipped_score = (
                score(flipped, preferred) if is_mandatory else score(mandatory, flipped)
            )
            result.append(max(0, flipped_score - base))
        return result

    return losses(mandatory, True), losses(preferred, False)


def experience_loss(
    mandatory: Sequence[RequirementMatch],
    preferred: Sequence[RequirementMatch],
    *,
    required_years: int | None,
    experience: ExperienceEstimate,
    config: ScoringConfig = DEFAULT_CONFIG,
    language: Language = "tr",
) -> int:
    """What the years cost: 0 when they do not lower the score, else the points they take.

    Give the same ``config`` and ``language`` the score was made with.
    """
    def score(estimate: ExperienceEstimate) -> ScoringResult:
        return score_matches(
            mandatory,
            preferred,
            required_years=required_years,
            experience=estimate,
            config=config,
            language=language,
        )

    now = score(experience)
    if now.breakdown.experience.multiplier >= 1.0 or not required_years:
        return 0
    enough = ExperienceEstimate(years=float(required_years), verifiable=True)
    full = score(enough).score
    return max(0, full - now.score)
