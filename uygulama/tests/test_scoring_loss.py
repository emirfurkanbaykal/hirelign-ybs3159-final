"""F2 (kırmızı iskelet): the loss of a missing requirement, and the guard on the formula (E10).

Loss = (the score when the requirement counts as met) - (the score now). The formula file is not
touched: ``test_formula_file_unchanged`` is green today and keeps it that way.
"""

import hashlib
from pathlib import Path

from app.schemas.matching import RequirementMatch
from app.schemas.skill import Skill
from app.services.scoring import ExperienceEstimate, score_matches

ROOT = Path(__file__).resolve().parent.parent
FORMULA = ROOT / "app" / "services" / "scoring" / "formula.py"
# SHA-256 of formula.py, line ends normalised to "\n", recorded in F0 (F2-AC-1).
# Recorded again on 22 December 2026: the product owner asked for a penalty on missing preferred
# skills. Its default is 0, so the documented numbers of the formula are what they were.
FORMULA_SHA256 = "10073a81cc1c1698f952875fade75fe4581949403ba9bf6d3a77c92b1cad9dd2"

ENOUGH = ExperienceEstimate(years=10.0, verifiable=True)
TWO_YEARS = ExperienceEstimate(years=2.0, verifiable=True)


def test_formula_file_unchanged() -> None:
    text = FORMULA.read_bytes().replace(b"\r\n", b"\n")

    assert hashlib.sha256(text).hexdigest() == FORMULA_SHA256


def skill(name: str) -> Skill:
    return Skill(original=name, canonical=name.casefold(), resolution="unchanged")


def met(name: str) -> RequirementMatch:
    return RequirementMatch(
        requirement=skill(name), candidate=skill(name), similarity=1.0, status="matched",
        method="exact",
    )  # fmt: skip


def gone(name: str) -> RequirementMatch:
    return RequirementMatch(
        requirement=skill(name), similarity=0.0, status="missing", method="none"
    )


def near(name: str, closest: str, similarity: float) -> RequirementMatch:
    return RequirementMatch(
        requirement=skill(name), candidate=skill(closest), similarity=similarity,
        status="missing", method="semantic",
    )  # fmt: skip


def counted_as_met(match: RequirementMatch) -> RequirementMatch:
    """The spec's way (F2-SPEC 2.1): the same requirement, candidate = requirement, exact."""
    return met(match.requirement.original)


def many(prefix: str, found: int, missing: int) -> list[RequirementMatch]:
    return [met(f"{prefix}{n}") for n in range(found)] + [
        gone(f"{prefix}{n}") for n in range(found, found + missing)
    ]


# Six fictional sets: (mandatory, preferred, required years, experience).
CASES = {
    # nine of ten met, the rest met: without the ceiling 82, with it 79; the gap is worth 21
    "ceiling_79": (many("Araç", 9, 1), [met("Docker"), met("Pandas")], None, ENOUGH),
    "no_mandatory_met": (
        [gone("Power BI"), gone("Tableau"), gone("Spark")],
        [met("Docker"), met("Pandas"), met("Git")],
        None,
        ENOUGH,
    ),
    # five of ten missing: the penalty is at its upper limit (30), each flip still counts
    "penalty_at_its_upper_limit": (
        many("Araç", 5, 5),
        [met("Docker"), gone("Kubernetes")],
        None,
        ENOUGH,
    ),
    "experience_multiplier": (
        [met("Python"), gone("Power BI")],
        [met("Docker"), gone("AWS")],
        5,
        TWO_YEARS,
    ),
    "near_miss_and_preferred": (
        [near("Power BI", "Tableau", 0.72), met("Python")],
        [near("Airflow", "Cron", 0.8), gone("AWS"), met("Docker")],
        3,
        ExperienceEstimate(years=3.5, verifiable=True),
    ),
    "preferred_only": (
        [],
        [gone("Docker"), met("SQL"), near("Spark", "Pandas", 0.66)],
        None,
        ENOUGH,
    ),
}


def expected_loss(
    mandatory: list[RequirementMatch],
    preferred: list[RequirementMatch],
    years: int | None,
    experience: ExperienceEstimate,
    side: str,
    index: int,
) -> int:
    """The definition: the score with this requirement counted as met, minus the score now."""
    base = score_matches(mandatory, preferred, required_years=years, experience=experience).score
    group = list(mandatory if side == "m" else preferred)
    if group[index].status == "matched":
        return 0
    group[index] = counted_as_met(group[index])
    flipped = score_matches(
        group if side == "m" else mandatory,
        preferred if side == "m" else group,
        required_years=years,
        experience=experience,
    ).score
    return flipped - base


def test_loss_equals_flipped_score_minus_score() -> None:
    from app.services.scoring.loss import requirement_losses

    for name, (mandatory, preferred, years, experience) in CASES.items():
        got_m, got_p = requirement_losses(
            mandatory, preferred, required_years=years, experience=experience
        )

        want_m = [expected_loss(mandatory, preferred, years, experience, "m", i)
                  for i in range(len(mandatory))]  # fmt: skip
        want_p = [expected_loss(mandatory, preferred, years, experience, "p", i)
                  for i in range(len(preferred))]  # fmt: skip
        assert got_m == want_m, name
        assert got_p == want_p, name
        assert all(loss >= 0 for loss in [*got_m, *got_p]), name


def test_ceiling_limit_penalty_and_multiplier_cases_pin_their_values() -> None:
    """F2-AC-2: the ceiling (79), the cap (20), the penalty limit (30) and the multiplier act."""
    from app.services.scoring.loss import requirement_losses

    mandatory, preferred, years, experience = CASES["ceiling_79"]
    base = score_matches(mandatory, preferred, required_years=years, experience=experience)
    assert base.score == 79
    assert base.breakdown.ceiling_applied
    got_m, got_p = requirement_losses(
        mandatory, preferred, required_years=years, experience=experience
    )
    assert got_m[-1] == 21
    assert got_m[:-1] == [0] * 9
    assert got_p == [0, 0]

    mandatory, preferred, years, experience = CASES["no_mandatory_met"]
    assert (
        score_matches(mandatory, preferred, required_years=years, experience=experience).score
        <= 20
    )

    mandatory, preferred, years, experience = CASES["penalty_at_its_upper_limit"]
    assert score_matches(
        mandatory, preferred, required_years=years, experience=experience
    ).breakdown.critical_penalty == 30.0

    mandatory, preferred, years, experience = CASES["experience_multiplier"]
    assert score_matches(
        mandatory, preferred, required_years=years, experience=experience
    ).breakdown.experience.multiplier < 1.0


def test_experience_loss_is_the_score_with_enough_years_minus_the_score() -> None:
    from app.services.scoring.loss import experience_loss

    mandatory, preferred = [met("Python")], [met("Docker")]
    short = ExperienceEstimate(years=0.5, verifiable=True)
    now = score_matches(mandatory, preferred, required_years=3, experience=short).score
    full = score_matches(mandatory, preferred, required_years=3, experience=ENOUGH).score
    assert now < 100
    assert experience_loss(mandatory, preferred, required_years=3, experience=short) == full - now
    assert full - now > 0

    assert experience_loss(mandatory, preferred, required_years=3, experience=ENOUGH) == 0
    assert experience_loss(mandatory, preferred, required_years=None, experience=short) == 0
    unverifiable = ExperienceEstimate(years=0.0, verifiable=False)
    assert experience_loss(mandatory, preferred, required_years=3, experience=unverifiable) == 0


def test_loss_module_imports_only_schemas_and_formula() -> None:
    """F2-AC-3: no network, model, clock or randomness; only schemas and the formula."""
    import ast

    from app.services.scoring import loss

    tree = ast.parse(Path(loss.__file__).read_text(encoding="utf-8"))
    allowed = (
        "app.schemas",
        "app.services.scoring.formula",
        "app.services.scoring.experience",
        "app.core.phrasing",  # the Language type only
    )
    stdlib = {"__future__", "collections.abc", "typing"}
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        for name in names:
            assert name in stdlib or name.startswith(allowed), name
    assert isinstance(loss.LOSS_VERSION, str) and loss.LOSS_VERSION


def test_loss_when_the_no_mandatory_cap_holds() -> None:
    """F2-AC-2: the cap of 20 (no mandatory met, partial credit only) is in force."""
    from app.services.scoring.loss import requirement_losses

    mandatory, preferred = [near("A", "B", 0.8)], [met("P1"), met("P2")]
    now = score_matches(mandatory, preferred, required_years=None, experience=ENOUGH)
    assert now.breakdown.cap_applied and now.score == 20

    mandatory_losses, preferred_losses = requirement_losses(
        mandatory, preferred, required_years=None, experience=ENOUGH
    )
    flipped = score_matches(
        [counted_as_met(mandatory[0])], preferred, required_years=None, experience=ENOUGH
    )
    assert mandatory_losses == [flipped.score - now.score] and preferred_losses == [0, 0]


def test_loss_uses_the_same_config_as_the_score() -> None:
    """The service scores with a config from the settings: the loss must use the same one."""
    from app.services.scoring.formula import ScoringConfig
    from app.services.scoring.loss import experience_loss, requirement_losses

    config = ScoringConfig(critical_gap_ceiling=50.0)
    mandatory, preferred = [met("A"), gone("B"), gone("C")], [met("P")]
    now = score_matches(mandatory, preferred, required_years=None, experience=ENOUGH, config=config)
    flipped = score_matches(
        [met("A"), counted_as_met(gone("B")), gone("C")], preferred, required_years=None,
        experience=ENOUGH, config=config,
    )  # fmt: skip

    losses, _ = requirement_losses(
        mandatory, preferred, required_years=None, experience=ENOUGH, config=config
    )
    assert losses[1] == flipped.score - now.score
    assert experience_loss(
        mandatory, preferred, required_years=3, experience=TWO_YEARS, config=config
    ) >= 0
