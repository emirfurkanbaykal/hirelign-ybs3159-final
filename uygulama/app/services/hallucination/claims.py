"""The CV a model's :class:`OptimizedCV` *claims*: the original with the model's words in it.

An ``OptimizedCV`` has no dates and no skill lists, but it does repeat the company and the job
title of each position, and it carries the rewritten sentences. To check it like any other
CV, this builds the CV it describes: the original, with each position's company, title and bullet
points taken from the model's answer. A company or title the model changed (or an invented
position) is then there to be compared with the original; everything the model cannot write
(dates, skills, education, contact) is the original's, so it cannot differ.
"""

from app.schemas.cv import CV, Project, WorkExperience
from app.schemas.optimization import OptimizedCV


def claimed_cv(original: CV, optimized: OptimizedCV) -> CV:
    """The CV that ``optimized`` describes, built on ``original`` (which is not changed)."""
    positions: list[WorkExperience] = []
    for entry in optimized.work_experience:
        base = (
            original.work_experience[entry.source_index]
            if entry.source_index < len(original.work_experience)
            else None
        )
        company = entry.company if entry.company or entry.job_title else (base and base.company)
        title = entry.job_title if entry.company or entry.job_title else (base and base.job_title)
        if not (company or title):
            continue  # the model named nothing: there is no claim to check
        positions.append(
            WorkExperience(
                company=company,
                job_title=title,
                location=base.location if base else None,
                start_date=base.start_date if base else None,
                end_date=base.end_date if base else None,
                bullet_points=(
                    [bullet.text for bullet in entry.bullet_points]
                    if entry.bullet_points
                    else (list(base.bullet_points) if base else [])
                ),
            )
        )
    projects = [project.model_copy(deep=True) for project in original.projects]
    for claimed in optimized.projects:
        if claimed.source_index < len(original.projects):
            project = projects[claimed.source_index]
            project.name = claimed.name or project.name
            project.bullet_points = [b.text for b in claimed.bullet_points] or project.bullet_points
        else:  # an invented project: it is there to be found
            bullets = [bullet.text for bullet in claimed.bullet_points]
            projects.append(Project(name=claimed.name or "?", bullet_points=bullets))
    summary = optimized.summary if optimized.summary is not None else original.summary
    return original.model_copy(
        update={"summary": summary, "work_experience": positions, "projects": projects}, deep=True
    )
