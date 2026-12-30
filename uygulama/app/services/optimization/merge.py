"""Small operations between a CV and the model's :class:`OptimizedCV`."""

from app.schemas.cv import CV
from app.schemas.optimization import OptimizedCV, OptimizedExperience


def has_text_to_rewrite(cv: CV) -> bool:
    """``True`` if the CV has a summary or at least one bullet point to rewrite."""
    return (
        bool(cv.summary)
        or any(position.bullet_points for position in cv.work_experience)
        or any(project.bullet_points for project in cv.projects)
    )


def untouched(cv: CV) -> OptimizedCV:
    """The answer for a CV with nothing to rewrite: its positions, with no bullet points."""
    return OptimizedCV(
        summary=None,
        work_experience=[
            OptimizedExperience(
                source_index=index, company=position.company, job_title=position.job_title
            )
            for index, position in enumerate(cv.work_experience)
        ],
    )


def apply_optimization(original: CV, optimized: OptimizedCV) -> CV:
    """The CV with the rewritten summary and bullets put in; all else is the original's.

    Company, title, project names, dates, skills, education and contact always come from
    ``original``: the model's answer cannot change them, whatever it says. A position or project
    the answer gives no bullets for keeps its original bullets. ``original`` itself is not changed.
    """
    result = original.model_copy(deep=True)
    if optimized.summary and original.summary:
        result.summary = optimized.summary
    for entry in optimized.work_experience:
        if 0 <= entry.source_index < len(result.work_experience) and entry.bullet_points:
            result.work_experience[entry.source_index].bullet_points = [
                bullet.text for bullet in entry.bullet_points
            ]
    for project in optimized.projects:
        if project.source_index < len(result.projects) and project.bullet_points:
            result.projects[project.source_index].bullet_points = [
                bullet.text for bullet in project.bullet_points
            ]
    return result
