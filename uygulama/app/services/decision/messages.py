"""The messages of the traffic-light tiers, in Turkish or English.

Each message is a template filled with what the :class:`ScoringResult` says: the score, the exact
missing critical skills, the improvable points and an experience shortfall. Nothing is invented,
so a message can only name what the calculation found.

A message says how things are and leaves the decision to the person: it never advises for or
against applying and promises nothing. RED and YELLOW name the required criteria the CV does not
show; RED adds that missing skills are never written into the CV. GREEN says most criteria appear.

Every tier also says, when it applies:

* that the posting asks for a minimum of years the CV dates could not prove (the score then left
  experience out, and the person should know it);
* that the score is a few points from another band (``borderline``), so the result is tentative.
"""

from app.core.phrasing import Language, format_number, join_names
from app.schemas.decision import MatchStatus
from app.schemas.scoring import ScoringResult

MAX_LISTED = 10  # the exact skills are listed; only an extreme list is shortened


def _shortfall(result: ScoringResult, language: Language) -> str | None:
    """A sentence about too little experience, or ``None`` if there is no (checked) shortfall."""
    experience = result.breakdown.experience
    if not (experience.verified and experience.required_years and experience.multiplier < 1.0):
        return None
    found = format_number(experience.found_years or 0.0, language)
    if language == "tr":
        return f"Deneyim süren {found} yıl; ilan en az {experience.required_years} yıl istiyor."
    return (
        f"Your experience is {found} years; the posting asks for at least "
        f"{experience.required_years}."
    )


def _unchecked(result: ScoringResult, language: Language) -> str | None:
    """A sentence when the posting asks for years the CV dates could not prove, else ``None``.

    It never blames the person: it says the score left experience out and how to fix that.
    """
    experience = result.breakdown.experience
    if experience.verified or not experience.required_years:
        return None
    years = experience.required_years
    if language == "tr":
        return (
            f"İlan en az {years} yıl deneyim istiyor; CV'ndeki tarihlerden süreyi "
            "hesaplayamadığımız için skor bunu hesaba katmadı. İş deneyimlerine başlangıç ve "
            "bitiş tarihi ekle."
        )
    return (
        f"The posting asks for at least {years} years of experience; the dates in your CV did "
        "not let us count yours, so the score leaves it out. Add start and end dates to your "
        "work experience."
    )


def _tentative(borderline: tuple[str, int] | None, language: Language) -> str | None:
    """A sentence for a score a few points from another band, else ``None``."""
    if borderline is None:
        return None
    direction, points = borderline
    if language == "tr":
        if direction == "up":
            return (
                f"Skorun bir üst banda yalnızca {points} puan uzakta: CV'nde zaten olan bir "
                "beceriyi daha açık göstermek sonucu değiştirebilir."
            )
        return (
            f"Skorun bir alt bandın sınırına {points} puan uzaklıkta: bu sonucu kesin değil, "
            "yaklaşık kabul et."
        )
    noun = "point" if points == 1 else "points"
    if direction == "up":
        return (
            f"Your score is only {points} {noun} below the next band: showing a skill you already "
            "have more clearly could change the result."
        )
    return (
        f"Your score is {points} {noun} above the band below: treat this result as approximate, "
        "not final."
    )


def build_message(
    status: MatchStatus,
    score: int,
    result: ScoringResult,
    language: Language,
    *,
    borderline: tuple[str, int] | None = None,
) -> str:
    """The message for ``status`` (see the module docstring)."""
    missing = join_names(result.missing_critical_skills, language, MAX_LISTED)
    improvable = join_names(result.improvable_points, language, MAX_LISTED)
    shortfall = _shortfall(result, language)
    turkish = language == "tr"
    parts = [f"Uyum skorun %{score}." if turkish else f"Your fit score is {score}%."]

    if status is MatchStatus.APPROVED:
        parts.append(
            "İlandaki koşulların çoğu CV'nde görünüyor."
            if turkish
            else "Most of the posting's criteria appear in your CV."
        )
        if improvable:
            parts.append(
                f"Sende varsa CV'nde gösterebileceğin beceriler: {improvable}."
                if turkish
                else f"Skills you can show if you have them: {improvable}."
            )
        if missing:
            parts.append(
                f"CV'nde görünmeyen zorunlu koşullar: {missing}."
                if turkish
                else f"Required criteria not in your CV: {missing}."
            )
        if shortfall:
            parts.append(shortfall)
    else:
        if missing:
            parts.append(
                f"İlandaki şu zorunlu koşullar CV'nde görünmüyor: {missing}."
                if turkish
                else f"These required criteria do not appear in your CV: {missing}."
            )
        if shortfall:
            parts.append(shortfall)
        if status is MatchStatus.LOCKED:
            parts.append(
                "Eksik beceriler CV'ne eklenmez; CV'nde olanlar bu ilana göre öne çıkarılabilir."
                if turkish
                else "Missing skills are never added to your CV; what is already there can be "
                "brought forward for this posting."
            )
        elif not missing and not shortfall and improvable:
            parts.append(
                f"Geliştirebileceğin alanlar: {improvable}."
                if turkish
                else f"Areas you can improve: {improvable}."
            )
        parts.append(
            "Başvurup başvurmamak senin kararın."
            if turkish
            else "Whether to apply is your decision."
        )
    for extra in (_unchecked(result, language), _tentative(borderline, language)):
        if extra:
            parts.append(extra)
    return " ".join(parts)
