"""A parsed CV or job posting together with its normalized skills (S2-3).

The parsed ``CV`` and ``JobPosting`` stay exactly as the language model extracted them (and as
the user corrected them). The normalized skills are kept beside them, never inside: the model
is not asked for canonical forms, so it cannot invent them.
"""

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.skill import Skill


class NormalizedCV(BaseModel):
    """A parsed CV and its skills in canonical form (each canonical form appears once per list).

    ``additional_skills`` are the languages and project technologies of the CV: not skills it
    lists as skills, but evidence a requirement can be matched against.
    """

    model_config = ConfigDict(extra="forbid")

    cv: CV
    technical_skills: list[Skill]
    soft_skills: list[Skill]
    additional_skills: list[Skill] = Field(default_factory=list)

    def all_skills(self) -> list[Skill]:
        """Everything the CV offers as evidence of a skill, each canonical form once.

        The technical and soft skills, then the languages and the project technologies (the
        ``additional_skills``): "İngilizce" in a language list meets an "English" requirement.
        """
        seen: set[str] = set()
        skills: list[Skill] = []
        for skill in (*self.technical_skills, *self.soft_skills, *self.additional_skills):
            if skill.canonical not in seen:
                seen.add(skill.canonical)
                skills.append(skill)
        return skills


class NormalizedJobPosting(BaseModel):
    """A parsed job posting and its skills in canonical form.

    Each canonical form appears once per list, and a skill that is mandatory is not repeated
    as preferred (mandatory wins), even if the posting wrote it twice in different words.
    """

    model_config = ConfigDict(extra="forbid")

    posting: JobPosting
    mandatory_skills: list[Skill]
    preferred_skills: list[Skill]
    soft_skills: list[Skill]
