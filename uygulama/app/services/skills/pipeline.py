"""Skill normalization in the parsing pipeline: parse, then normalize all skills in one batch.

``NormalizingCVParser`` and ``NormalizingJobPostingParser`` wrap the parsers of S1-3 and S2-2.
They return the parsed CV or posting unchanged, plus its skills in canonical form
(:mod:`app.schemas.normalized`). All skills of one CV or posting go to the normalizer in a
single call, so there is at most one model request per document, however many skills it has.
"""

from collections.abc import Collection, Sequence

from app.core.cv import CVParser
from app.core.job_posting import JobPostingParser
from app.core.skills import SkillNormalizer
from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.normalized import NormalizedCV, NormalizedJobPosting
from app.schemas.skill import Skill


def dedupe_by_canonical(skills: Sequence[Skill], taken: Collection[str] = ()) -> list[Skill]:
    """Keep the first skill of each canonical form, and none whose form is in ``taken``.

    "JS" and "JavaScript" in one list are one skill for the matching engine; the first wording
    is kept as the original.
    """
    seen = set(taken)
    unique: list[Skill] = []
    for skill in skills:
        if skill.canonical not in seen:
            seen.add(skill.canonical)
            unique.append(skill)
    return unique


async def normalize_cv(cv: CV, normalizer: SkillNormalizer) -> NormalizedCV:
    """Normalize the skills of ``cv``, its languages and its project technologies in one batch."""
    technical, soft = cv.skills.technical_skills, cv.skills.soft_skills
    extra = _additional_names(cv)
    skills = await normalizer.normalize([*technical, *soft, *extra])
    listed = dedupe_by_canonical(skills[: len(technical) + len(soft)])
    return NormalizedCV(
        cv=cv,
        technical_skills=dedupe_by_canonical(skills[: len(technical)]),
        soft_skills=dedupe_by_canonical(skills[len(technical) : len(technical) + len(soft)]),
        additional_skills=dedupe_by_canonical(
            skills[len(technical) + len(soft) :], taken={skill.canonical for skill in listed}
        ),
    )


def _additional_names(cv: CV) -> list[str]:
    """Names of the CV's languages and project technologies, each written form once."""
    names = [language.name for language in cv.languages]
    names += [technology for project in cv.projects for technology in project.technologies]
    seen: set[str] = set()
    unique: list[str] = []
    for name in names:
        if name.casefold() not in seen:
            seen.add(name.casefold())
            unique.append(name)
    return unique


async def normalize_job_posting(
    posting: JobPosting, normalizer: SkillNormalizer
) -> NormalizedJobPosting:
    """Normalize the three skill lists of ``posting`` in one batch (mandatory beats preferred)."""
    mandatory_count = len(posting.mandatory_skills)
    preferred_count = len(posting.preferred_skills)
    skills = await normalizer.normalize(
        [*posting.mandatory_skills, *posting.preferred_skills, *posting.soft_skills]
    )
    mandatory = dedupe_by_canonical(skills[:mandatory_count])
    preferred = dedupe_by_canonical(
        skills[mandatory_count : mandatory_count + preferred_count],
        taken={skill.canonical for skill in mandatory},
    )
    return NormalizedJobPosting(
        posting=posting,
        mandatory_skills=mandatory,
        preferred_skills=preferred,
        soft_skills=dedupe_by_canonical(skills[mandatory_count + preferred_count :]),
    )


class NormalizingCVParser:
    """A CV parser whose result also carries the canonical skills."""

    def __init__(self, parser: CVParser, normalizer: SkillNormalizer) -> None:
        self._parser = parser
        self._normalizer = normalizer

    async def parse(self, text: str) -> NormalizedCV:
        """Parse ``text`` with the wrapped parser, then normalize its skills."""
        return await normalize_cv(await self._parser.parse(text), self._normalizer)


class NormalizingJobPostingParser:
    """A job posting parser whose result also carries the canonical skills."""

    def __init__(self, parser: JobPostingParser, normalizer: SkillNormalizer) -> None:
        self._parser = parser
        self._normalizer = normalizer

    async def parse(self, text: str) -> NormalizedJobPosting:
        """Parse ``text`` with the wrapped parser, then normalize its skills."""
        return await normalize_job_posting(await self._parser.parse(text), self._normalizer)
