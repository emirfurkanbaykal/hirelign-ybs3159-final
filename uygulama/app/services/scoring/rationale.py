"""The short explanation of a score, written from the numbers of the calculation.

No model writes it: each sentence is a template filled with the figures of the
:class:`~app.schemas.scoring.ScoreBreakdown`, in Turkish or English. So the text can only say what
the calculation did, e.g. "Score is 74% because 4 of 5 mandatory skills are met; missing critical
skill: Kubernetes (-10 points); 2 of 2 preferred skills are met."
"""

from collections.abc import Sequence
from typing import TYPE_CHECKING

from app.core.phrasing import Language, format_number, join_names
from app.schemas.scoring import ScoreBreakdown

if TYPE_CHECKING:  # the config is only needed for the numbers shown in the text
    from app.services.scoring.formula import ScoringConfig


def build_rationale(
    score: int,
    breakdown: ScoreBreakdown,
    missing_critical: Sequence[str],
    improvable: Sequence[str],
    config: "ScoringConfig",
    language: Language,
) -> str:
    """The explanation of ``score``, one clause per thing that moved it."""
    turkish = language == "tr"
    parts: list[str] = []
    total, met = breakdown.mandatory_total, breakdown.mandatory_met

    if total:
        if turkish:
            parts.append(
                f"hiçbir zorunlu beceri karşılanmıyor (0/{total})"
                if met == 0
                else f"{met}/{total} zorunlu beceri karşılanıyor"
            )
        elif met == total:
            parts.append(f"all {total} mandatory skills are met")
        elif met == 0:
            parts.append(f"none of the {total} mandatory skills is met")
        else:
            parts.append(f"{met} of {total} mandatory skills are met")
    if missing_critical:
        points = format_number(breakdown.critical_penalty, language)
        if turkish:
            parts.append(
                f"eksik kritik beceri: {join_names(missing_critical, language)} (-{points} puan)"
            )
        else:
            label = "skills" if len(missing_critical) > 1 else "skill"
            parts.append(
                f"missing critical {label}: {join_names(missing_critical, language)} "
                f"(-{points} points)"
            )

    if breakdown.preferred_total:
        met_preferred, total_preferred = breakdown.preferred_met, breakdown.preferred_total
        if turkish:
            text = f"{met_preferred}/{total_preferred} tercih edilen beceri karşılanıyor"
        else:
            text = f"{met_preferred} of {total_preferred} preferred skills are met"
        if improvable:
            text += (
                f" (eksik: {join_names(improvable, language)})"
                if turkish
                else f" (missing: {join_names(improvable, language)})"
            )
        if breakdown.preferred_penalty > 0:
            points = format_number(breakdown.preferred_penalty, language)
            text += f" (-{points} puan)" if turkish else f" (-{points} points)"
        parts.append(text)

    if breakdown.judge_matched:
        count = breakdown.judge_matched
        parts.append(
            f"{count} gereksinim, CV'deki daha özel bir becerinin onu karşıladığı doğrulanarak "
            "eşleştirildi"
            if turkish
            else f"{count} {'requirement was' if count == 1 else 'requirements were'} matched "
            "because a more specific skill in the CV meets it"
        )
    if breakdown.partial_credit > 0:
        parts.append(
            "benzer ama eşiğin altındaki beceriler kısmi puan aldı"
            if turkish
            else "similar skills below the threshold earned partial credit"
        )

    experience = breakdown.experience
    if experience.required_years:
        if not experience.verified:
            parts.append(
                "deneyim doğrulanamadı: CV'deki işlerin tarihleri okunamadı"
                if turkish
                else "experience could not be checked because the CV has no readable job dates"
            )
        elif experience.multiplier < 1.0:
            found = format_number(experience.found_years or 0.0, language)
            percent = f"{experience.multiplier * 100:.0f}"
            parts.append(
                f"deneyim {found} yıl, aranan {experience.required_years} yıl; "
                f"skor %{percent} ile çarpıldı"
                if turkish
                else f"experience is {found} years against {experience.required_years} required, "
                f"which scales the score to {percent}%"
            )
        else:
            parts.append(
                f"{experience.required_years} yıllık deneyim koşulu karşılanıyor"
                if turkish
                else f"the {experience.required_years}-year experience requirement is met"
            )

    if breakdown.ceiling_applied and not breakdown.cap_applied:
        ceiling = format_number(config.critical_gap_ceiling, language)
        parts.append(
            f"eksik kritik beceri olduğu için skor en fazla %{ceiling} olabilir"
            if turkish
            else f"a critical skill is missing, so the score is held at {ceiling}% at most"
        )
    if breakdown.cap_applied:
        cap = format_number(config.no_mandatory_cap, language)
        parts.append(
            f"hiçbir zorunlu beceri karşılanmadığı için skor en fazla %{cap} olabilir"
            if turkish
            else f"no mandatory skill is met, so the score is capped at {cap}%"
        )

    opening = f"Skor %{score}: " if turkish else f"Score is {score}% because "
    return opening + "; ".join(parts) + "."
