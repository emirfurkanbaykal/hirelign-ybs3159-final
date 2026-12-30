"""Scoring service: S2-4 matches in, a deterministic score out.

The service does the part that needs the outside world (embedding the skills, reading the
date of today) and hands the numbers to the pure formula in :mod:`.formula`.

* All mandatory and preferred requirements are matched against everything the CV offers in
  **one** call of the semantic matcher (one batch of embeddings, one matrix product).
* The years of experience come from the dates of the CV's jobs.
* A phrase the CV writes in the sentences of its positions or projects (not a tool of the
  dictionary) counts, although its skill list leaves it out (:mod:`app.services.skills.practice`).
* Skills the posting offers as options ("Python, Java vb.") count as **one** requirement, met by
  any option; an open-ended group ("vb.", "or similar") also lets the judge accept a similar
  skill. The field of study ("Bilgisayar Mühendisliği veya ilgili bölümler") is one more
  requirement, matched against the departments of the CV's education.
* The score itself is :func:`~app.services.scoring.formula.score_matches`: arithmetic only.

Privacy: skill names are never logged; log lines hold counts only.
"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date

from app.core.matching import RequirementJudge, RequirementMatcher
from app.core.scoring import Language, NoScorableRequirementsError
from app.core.text import fold
from app.schemas.job_posting import FieldOfStudy
from app.schemas.matching import RequirementMatch
from app.schemas.normalized import NormalizedCV, NormalizedJobPosting
from app.schemas.scoring import ScoringResult
from app.schemas.skill import Skill
from app.services.judge.questions import FIELD_PREFIX, OPTIONS_PREFIX
from app.services.judge.questions import REQUIREMENT_WORDS as _WORDS
from app.services.languages import language_matches
from app.services.scoring.experience import ExperienceEstimate, estimate_experience
from app.services.scoring.formula import DEFAULT_CONFIG, ScoringConfig, score_matches
from app.services.skills.dictionary import SkillDictionary
from app.services.skills.practice import met_in_practice

logger = logging.getLogger(__name__)

# Without a judge, a related field of study ("veya ilgili bölümler") is accepted from this
# similarity of the department names up. Below the skill threshold on purpose: "Yazılım
# Mühendisliği" is not the same department as "Bilgisayar Mühendisliği", but it is a related one.
RELATED_FIELD_SIMILARITY = 0.6
# Without a judge, an open group ("AutoCAD, SolidWorks vb.") is met by a CV skill this similar to
# one of its examples: another tool of the same kind ("FreeCAD"), never a merely related skill.
SIMILAR_OPTION_SIMILARITY = 0.7

OPTIONS_CANONICAL_PREFIX = OPTIONS_PREFIX
FIELD_CANONICAL_PREFIX = FIELD_PREFIX


def _named(text: str, prefix: str = "") -> Skill:
    """A requirement the posting states in words of its own (not a normalized skill).

    ``prefix`` marks what it is (a group of options, a field of study), so a report can tell it
    from a skill: the person can tick "I have this skill", never "I have this department".
    """
    return Skill(
        original=text.strip(), canonical=prefix + text.strip().casefold(), resolution="unchanged"
    )


def _similar_enough(match: RequirementMatch, language: Language) -> RequirementMatch:
    """An open group still missing is met by a close enough tool of the same kind (no judge)."""
    open_group = match.requirement.canonical.startswith(OPTIONS_CANONICAL_PREFIX) and (
        match.requirement.original.endswith(_WORDS[language]["similar"])
    )
    if (
        not open_group
        or match.status == "matched"
        or match.candidate is None
        or match.similarity < SIMILAR_OPTION_SIMILARITY
    ):
        return match
    return RequirementMatch(
        requirement=match.requirement,
        candidate=match.candidate,
        similarity=match.similarity,
        status="matched",
        method="semantic",
    )


def collapse_alternatives(
    job: NormalizedJobPosting, matches: list[RequirementMatch], language: Language
) -> tuple[list[RequirementMatch], int]:
    """One match per group of options (the best option's), placed where its first option was.

    Returns the matches and how many of them are mandatory (a group is mandatory when one of
    its options is). ``matches`` holds the mandatory requirements first, as the service built it.
    """
    split = len(job.mandatory_skills)
    position = {fold(match.requirement.original): index for index, match in enumerate(matches)}
    words = _WORDS[language]
    replaced: dict[int, RequirementMatch] = {}
    dropped: set[int] = set()
    for group in job.posting.skill_alternatives:
        places = sorted({position[fold(o)] for o in group.options if fold(o) in position})
        if not places or (len(places) < 2 and not group.open_ended):
            continue
        best = max(
            (matches[place] for place in places),
            key=lambda match: (match.status == "matched", match.similarity),
        )
        names = " / ".join(matches[place].requirement.original for place in places)
        label = f"{names} {words['similar']}" if group.open_ended else names
        first = places[0]
        if any(place < split for place in places) and first >= split:
            first = next(place for place in places if place < split)  # never shown as a plus
        replaced[first] = best.model_copy(
            update={"requirement": _named(label, OPTIONS_CANONICAL_PREFIX)}
        )
        dropped.update(place for place in places if place != first)
    if not replaced:
        return matches, split
    kept = [
        replaced.get(index, match) for index, match in enumerate(matches) if index not in dropped
    ]
    mandatory = sum(1 for index in range(len(matches)) if index < split and index not in dropped)
    return kept, mandatory


@dataclass(frozen=True, slots=True)
class ScoredMatches:
    """A score and the matches it was made of (what a loss or a label is worked out from).

    ``mandatory`` and ``preferred`` are exactly what went into the formula (spoken-language
    requirements included), in the order of the posting.
    """

    result: ScoringResult
    mandatory: list[RequirementMatch]
    preferred: list[RequirementMatch]
    required_years: int | None
    experience: ExperienceEstimate
    config: ScoringConfig
    language: Language
    unscored: tuple[str, ...] = ()  # the posting's other requirements, then soft skills (E76)
    not_counted: tuple[str, ...] = ()  # statements the reader did not take for requirements


def _unique(items: Sequence[str]) -> tuple[str, ...]:
    """The items in order, trimmed, without blanks and without repeats (``fold``)."""
    seen: set[str] = set()
    kept: list[str] = []
    for item in items:
        text = item.strip()
        if text and fold(text) not in seen:
            seen.add(fold(text))
            kept.append(text)
    return tuple(kept)


class ScoringService:
    """Scores a normalized CV against a normalized job posting."""

    def __init__(
        self,
        matcher: RequirementMatcher,
        *,
        config: ScoringConfig = DEFAULT_CONFIG,
        today: Callable[[], date] = date.today,
        judge: RequirementJudge | None = None,
    ) -> None:
        """Create the service.

        Args:
            matcher: The semantic matcher of S2-4.
            config: The numbers of the formula.
            today: Gives the date "Present" means in a CV (replaced in tests).
            judge: Gives the requirements the matcher left open a second look (``None``: no
                second look, embeddings only).
        """
        self._judge = judge
        self._matcher = matcher
        self._config = config
        self._today = today
        self._dictionary = SkillDictionary.bundled()

    async def score(
        self,
        job: NormalizedJobPosting,
        cv: NormalizedCV,
        *,
        language: Language = "tr",
        as_of: date | None = None,
    ) -> ScoringResult:
        """Score ``cv`` against ``job`` (see :class:`app.core.scoring.ScoringEngine`)."""
        return (await self.score_with_matches(job, cv, language=language, as_of=as_of)).result

    async def score_with_matches(
        self,
        job: NormalizedJobPosting,
        cv: NormalizedCV,
        *,
        language: Language = "tr",
        as_of: date | None = None,
    ) -> ScoredMatches:
        """Like :meth:`score`, and gives the matches the score was made of as well."""
        spoken = job.posting.language_requirements
        study = job.posting.field_of_study
        if not job.mandatory_skills and not job.preferred_skills and not spoken and not study:
            raise NoScorableRequirementsError(
                "The posting lists no mandatory or preferred skills to compare the CV with."
            )
        requirements = [*job.mandatory_skills, *job.preferred_skills]
        candidates = cv.all_skills()
        matches = await self._matcher.match(requirements, candidates) if requirements else []
        matches = met_in_practice(matches, cv.cv, self._dictionary)
        matches, split = collapse_alternatives(job, matches, language)
        if self._judge is not None and matches:
            matches = await self._second_look(matches, candidates)
        elif matches:
            matches = [_similar_enough(match, language) for match in matches]
        if study is not None:
            field = await self._field_of_study(study, cv, language)
            if study.required:
                matches.insert(split, field)
                split += 1
            else:
                matches.append(field)
        # Spoken languages are checked against the CV's Languages section, with the level. Other
        # requirements (a degree, a portfolio) are not scored: they are shown as information.
        required = language_matches([item for item in spoken if item.required], cv.cv.languages)
        optional = language_matches([item for item in spoken if not item.required], cv.cv.languages)

        mandatory_matches = [*matches[:split], *required]
        preferred_matches = [*matches[split:], *optional]
        required_years = job.posting.minimum_years_of_experience
        experience = estimate_experience(cv.cv, as_of or self._today())
        result = score_matches(
            mandatory_matches,
            preferred_matches,
            required_years=required_years,
            experience=experience,
            config=self._config,
            language=language,
        )
        result = result.with_met_by(
            {
                match.requirement.original: match.candidate.original
                for match in (*mandatory_matches, *preferred_matches)
                if match.status == "matched" and match.candidate is not None
            }
        )
        breakdown = result.breakdown
        logger.info(
            "scored score=%d mandatory=%d/%d preferred=%d/%d critical_missing=%d capped=%s",
            result.score,
            breakdown.mandatory_met,
            breakdown.mandatory_total,
            breakdown.preferred_met,
            breakdown.preferred_total,
            len(result.missing_critical_skills),
            breakdown.cap_applied,
        )
        return ScoredMatches(
            result=result,
            mandatory=mandatory_matches,
            preferred=preferred_matches,
            required_years=required_years,
            experience=experience,
            config=self._config,
            language=language,
            unscored=_unique([*job.posting.other_requirements, *job.posting.soft_skills]),
            not_counted=_unique(job.posting.not_counted),
        )

    async def _field_of_study(
        self, study: FieldOfStudy, cv: NormalizedCV, language: Language
    ) -> RequirementMatch:
        """The posting's departments against the CV's (the field of study, else the degree)."""
        words = _WORDS[language]
        names = " / ".join(study.fields)
        label = f"{words['field']}: {names}"
        if study.related_accepted:
            label = f"{label} {words['related']}"
        requirement = _named(label, FIELD_CANONICAL_PREFIX)
        studied = [
            _named(text)
            for entry in cv.cv.education
            if (text := entry.field_of_study or entry.degree)
        ]
        if not studied:
            return RequirementMatch(
                requirement=requirement, similarity=0.0, status="missing", method="none"
            )
        found = await self._matcher.match([_named(field) for field in study.fields], studied)
        best = max(found, key=lambda match: (match.status == "matched", match.similarity))
        if best.status == "matched" or not study.related_accepted:
            return best.model_copy(update={"requirement": requirement})
        if self._judge is not None:
            [verdict] = await self._judge.judge([requirement], studied)
            if verdict is not None:
                return RequirementMatch(
                    requirement=requirement,
                    candidate=verdict,
                    similarity=best.similarity,
                    status="matched",
                    method="judge",
                )
        elif best.candidate is not None and best.similarity >= RELATED_FIELD_SIMILARITY:
            return RequirementMatch(
                requirement=requirement,
                candidate=best.candidate,
                similarity=best.similarity,
                status="matched",
                method="semantic",
            )
        return best.model_copy(update={"requirement": requirement})

    async def _second_look(
        self, matches: list[RequirementMatch], candidates: Sequence[Skill]
    ) -> list[RequirementMatch]:
        """Let the judge look at the requirements still open; a verified answer makes a match."""
        assert self._judge is not None  # the caller checked
        open_positions = [
            position for position, match in enumerate(matches) if match.status == "missing"
        ]
        if not open_positions:
            return matches
        verdicts = await self._judge.judge(
            [matches[position].requirement for position in open_positions], candidates
        )
        judged = list(matches)
        for position, skill in zip(open_positions, verdicts, strict=True):
            if skill is not None:
                judged[position] = RequirementMatch(
                    requirement=matches[position].requirement,
                    candidate=skill,
                    similarity=matches[position].similarity,
                    status="matched",
                    method="judge",
                )
        return judged
