"""Surfacing: put the skills a candidate's own experience text names into the skills list.

Why this step exists. The scoring engine (S2-5) looks at the skill lists, the languages and the
project technologies of a CV, not at its sentences; and the tailoring loop (S3-1 to S3-3) only
rewrites sentences, and must not add skills the candidate lacks. So a tailored CV, scored by the
same engine, can never score differently than the original: the uplift would always be zero.

What does change a real CV's match is the common ATS practice this step does: a job requirement
that the candidate demonstrably *wrote about* in an experience bullet, but never listed as a skill,
is added to the skills list, in the employer's wording. Nothing is invented: the requirement is
named in the candidate's original text (under any of its known names), only dictionary skills are
surfaced, and the hallucination validator checks the result like any other CV.
"""

from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.services.skills import SkillDictionary
from app.services.skills.evidence import count_mentions, cv_text, surface_forms
from app.services.skills.matching import ascii_fold, skill_key


def _identity(term: str, dictionary: SkillDictionary) -> str:
    entry = dictionary.lookup(term)
    return entry.canonical if entry is not None else (skill_key(term) or ascii_fold(term))


def surface_evidenced_skills(
    original: CV, tailored: CV, job: JobPosting, dictionary: SkillDictionary
) -> tuple[CV, list[str]]:
    """``tailored`` with the evidenced requirements added to its skills list, and which they are.

    ``original`` is the candidate's own text (the evidence); ``tailored`` is not changed.
    """
    listed = {
        _identity(name, dictionary)
        for name in (
            *tailored.skills.technical_skills,
            *tailored.skills.soft_skills,
            *(language.name for language in tailored.languages),
            *(tech for project in tailored.projects for tech in project.technologies),
        )
    }
    text = cv_text(original)
    added: list[str] = []
    for requirement in dict.fromkeys([*job.mandatory_skills, *job.preferred_skills]):
        identity = _identity(requirement, dictionary)
        if identity in listed or dictionary.lookup(requirement) is None:
            continue
        if count_mentions(text, surface_forms(requirement, dictionary)) > 0:
            added.append(requirement)
            listed.add(identity)
    result = tailored.model_copy(deep=True)
    result.skills.technical_skills.extend(added)
    return result, added
