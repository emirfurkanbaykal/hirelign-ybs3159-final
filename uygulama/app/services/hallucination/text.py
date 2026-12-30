"""The text of a CV: what the candidate wrote, and the free-text fields a model may rewrite."""

from app.schemas.cv import CV, SkillSet
from app.services.skills.evidence import cv_text


def original_text(cv: CV) -> str:
    """Everything the candidate wrote in the CV, except the contact details."""
    return cv_text(cv)


def attested_skills(cv: CV) -> list[str]:
    """The skills the person added and confirmed themselves (S7-6), as written."""
    return list(cv.skills.user_attested)


def attested_languages(cv: CV) -> list[str]:
    """The languages the person added and confirmed themselves (S8-3), as written."""
    return list(cv.skills.user_attested_languages)


def without_attested(cv: CV) -> CV:
    """The CV as it was before the person confirmed any skill: the same, without those skills.

    A confirmed skill is the person's word that they have it, not something the CV shows. So it
    counts as a skill, but never as evidence for a sentence: what the CV *says* (its words, its
    numbers, its tools) is read from this copy.
    """
    attested = {skill.casefold() for skill in cv.skills.user_attested}
    attested_spoken = {name.casefold() for name in cv.skills.user_attested_languages}
    if not attested and not attested_spoken:
        return cv
    skills = cv.skills
    plain = SkillSet(
        technical_skills=[s for s in skills.technical_skills if s.casefold() not in attested],
        soft_skills=list(skills.soft_skills),
        categories=list(skills.categories),  # the schema drops the groups' confirmed skills
    )
    spoken = [item for item in cv.languages if item.name.casefold() not in attested_spoken]
    return cv.model_copy(update={"skills": plain, "languages": spoken})


def free_texts(cv: CV) -> list[tuple[str, str]]:
    """The sentences of a CV as ``(where, text)``: summary, bullet points, descriptions.

    These are the fields a model rewrites, so they are where an invented tool or number hides.
    """
    texts: list[tuple[str, str]] = []
    if cv.summary:
        texts.append(("summary", cv.summary))
    for index, position in enumerate(cv.work_experience):
        for number, bullet in enumerate(position.bullet_points):
            texts.append((f"work_experience[{index}].bullet_points[{number}]", bullet))
    for index, entry in enumerate(cv.education):
        for number, highlight in enumerate(entry.highlights):
            texts.append((f"education[{index}].highlights[{number}]", highlight))
    for index, project in enumerate(cv.projects):
        if project.description:
            texts.append((f"projects[{index}].description", project.description))
        for number, bullet in enumerate(project.bullet_points):
            texts.append((f"projects[{index}].bullet_points[{number}]", bullet))
    return texts
