"""Server consistency check of the saved snapshot (K3-05, E112): the score agrees with statuses."""

# ruff: noqa: E501
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.vault import SavedAnalysisWrite


def row(name: str, kind: str, status: str, loss: int, **extra: Any) -> dict[str, Any]:
    return {
        "requirement": name,
        "kind": kind,
        "type": "skill",
        "status": status,
        "closest": None,
        "loss": loss,
    } | extra


def snapshot(score: int, rows: list[dict[str, Any]], **experience: Any) -> dict[str, Any]:
    exp = {"required_years": None, "found_years": None, "loss": 0} | experience
    return {"analysis_version": 1, "score": score, "requirements": rows, "experience": exp}


def test_a_cheat_score_100_with_a_missing_requirement_and_no_loss_is_refused() -> None:
    body = snapshot(100, [row("Power BI", "mandatory", "missing", 0), row("SQL", "mandatory", "matched", 0)])
    with pytest.raises(ValidationError, match="score"):
        SavedAnalysisWrite.model_validate(body)


def test_a_missing_mandatory_with_zero_loss_and_a_high_score_is_refused() -> None:
    body = snapshot(85, [row("Power BI", "mandatory", "missing", 0), row("SQL", "mandatory", "matched", 0)])
    with pytest.raises(ValidationError):
        SavedAnalysisWrite.model_validate(body)


def test_an_all_matched_snapshot_with_a_score_below_100_is_refused() -> None:
    body = snapshot(40, [row("SQL", "mandatory", "matched", 0), row("Python", "mandatory", "matched", 0)])
    with pytest.raises(ValidationError):
        SavedAnalysisWrite.model_validate(body)


def test_an_all_matched_snapshot_scoring_100_is_accepted() -> None:
    body = snapshot(100, [row("SQL", "mandatory", "matched", 0), row("Python", "preferred", "matched", 0)])
    SavedAnalysisWrite.model_validate(body)


def test_an_honest_snapshot_is_accepted() -> None:
    # One of two mandatory met: coverage 50, penalty 5 -> 45; the missing one would give 100.
    body = snapshot(45, [row("Power BI", "mandatory", "missing", 55), row("SQL", "mandatory", "matched", 0)])
    SavedAnalysisWrite.model_validate(body)


def test_a_score_above_what_the_statuses_allow_is_refused() -> None:
    # Two mandatory missing: the ceiling is 79 and near misses cannot lift it to 90.
    body = snapshot(90, [row("A", "mandatory", "missing", 5), row("B", "mandatory", "missing", 5)])
    with pytest.raises(ValidationError, match="score"):
        SavedAnalysisWrite.model_validate(body)


def test_a_snapshot_without_rows_is_still_checked_only_for_the_room() -> None:
    SavedAnalysisWrite.model_validate(snapshot(50, []))


def test_what_the_engine_itself_produces_is_never_refused() -> None:
    """Property check: random matches, the real formula and losses, then the snapshot validates."""
    import random

    from app.core.config import get_settings
    from app.schemas.matching import RequirementMatch
    from app.schemas.skill import Skill
    from app.services.match.mine import requirement_status
    from app.services.scoring.experience import ExperienceEstimate
    from app.services.scoring.formula import DEFAULT_CONFIG, gap_type, score_matches
    from app.services.scoring.loss import experience_loss, requirement_losses
    from app.services.scoring.settings_config import scoring_config

    config = scoring_config(get_settings())
    rng = random.Random(7)

    def make(index: int) -> RequirementMatch:
        skill = Skill(original=f"s{index}", canonical=f"s{index}", resolution="unchanged")
        roll = rng.random()
        if roll < 0.4:
            return RequirementMatch(
                requirement=skill, candidate=skill, similarity=1.0, status="matched", method="exact"
            )
        similarity = rng.choice([0.0, 0.5, 0.66, 0.7, 0.8, 0.84])
        return RequirementMatch(
            requirement=skill,
            candidate=skill if similarity else None,
            similarity=similarity,
            status="missing",
            method="semantic" if similarity else "none",
        )

    for _ in range(300):
        mandatory = [make(i) for i in range(rng.randint(0, 8))]
        preferred = [make(100 + i) for i in range(rng.randint(0, 8))]
        if not mandatory and not preferred:
            continue
        years = rng.choice([None, 2, 5])
        estimate = ExperienceEstimate(years=rng.choice([0.0, 1.0, 3.0, 9.0]), verifiable=rng.random() < 0.8)
        result = score_matches(mandatory, preferred, required_years=years, experience=estimate, config=config)
        m_loss, p_loss = requirement_losses(mandatory, preferred, required_years=years, experience=estimate, config=config)
        rows = []
        for kind, group, losses in (("mandatory", mandatory, m_loss), ("preferred", preferred, p_loss)):
            for match, loss in zip(group, losses, strict=True):
                status = requirement_status(match, gap_type(match.requirement.canonical))
                rows.append(
                    row(
                        match.requirement.original,
                        kind,
                        status,
                        0 if status == "matched" else loss,
                        closest=None if status in {"matched", "missing"} else "x",
                    )
                )
        check = result.breakdown.experience
        body = snapshot(
            result.score,
            rows,
            required_years=check.required_years,
            found_years=check.found_years,
            loss=experience_loss(mandatory, preferred, required_years=years, experience=estimate, config=config),
        )
        SavedAnalysisWrite.model_validate(body)
    assert DEFAULT_CONFIG.mandatory_weight == 0.8


def test_the_check_uses_the_engines_settings_not_the_default_config(monkeypatch: pytest.MonkeyPatch) -> None:
    # With APPROVED_THRESHOLD 70 the engine caps a missing mandatory at 69, not 79.
    from app.core import config

    custom = config.Settings(approved_threshold=70, locked_threshold=50)
    monkeypatch.setattr(config, "get_settings", lambda: custom)
    rows = [row("A", "mandatory", "missing", 31)] + [row(f"S{i}", "mandatory", "matched", 0) for i in range(9)]
    SavedAnalysisWrite.model_validate(snapshot(69, rows))


def test_a_snapshot_kept_under_the_old_penalty_still_opens() -> None:
    """The penalty was halved: a list saved before must open, a new save is checked as always."""
    from app.schemas.vault import SavedAnalysis

    old = snapshot(40, [row("Power BI", "mandatory", "missing", 60), row("SQL", "mandatory", "matched", 0)])
    with pytest.raises(ValidationError, match="score"):
        SavedAnalysisWrite.model_validate(old)
    assert SavedAnalysis.model_validate(old | {"analyzed_at": "2026-12-20T10:00:00Z"}).score == 40


def test_three_missing_of_twelve_cost_fifteen_points_and_not_thirty() -> None:
    rows = [row(f"M{i}", "mandatory", "missing", 13) for i in range(3)]
    rows += [row(f"S{i}", "mandatory", "matched", 0) for i in range(9)]
    SavedAnalysisWrite.model_validate(snapshot(60, rows))
    with pytest.raises(ValidationError, match="score"):
        SavedAnalysisWrite.model_validate(snapshot(45, rows))
