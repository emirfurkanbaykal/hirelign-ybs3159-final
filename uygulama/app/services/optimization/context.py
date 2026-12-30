"""What the model is shown: the CV without contact details, the job posting and the gaps.

Data minimization: name, e-mail, phone and links (also the project links) are never sent to the
model: it does not need them to rewrite a bullet point, and it must not be able to repeat them.
The same goes for everything the model does not rewrite and that names a third person: the
**references** (S7-2: never sent, whatever the CV holds), the project supervisor, and the
leadership and volunteering entries. ``apply_optimization`` carries those over from the original.
"""

from collections.abc import Sequence
from typing import Any

from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.services.hallucination.text import without_attested
from app.services.optimization.guards import ForbiddenTerm

IMPORTANCE = {"mandatory": "critical", "preferred": "preferred", "attested": "listed_only"}


def cv_context(cv: CV) -> dict[str, Any]:
    """The CV for the prompt: positions and bullets carry the indexes the answer refers to."""
    return {
        "summary": cv.summary,
        "work_experience": [
            {
                "index": index,
                "company": position.company,
                "job_title": position.job_title,
                "location": position.location,
                "start_date": position.start_date,
                "end_date": position.end_date,
                "bullet_points": [
                    {"index": number, "text": text}
                    for number, text in enumerate(position.bullet_points)
                ],
            }
            for index, position in enumerate(cv.work_experience)
        ],
        "skills": without_attested(cv).skills.model_dump(
            mode="json", exclude={"user_attested", "user_attested_languages"}
        ),
        "education": [item.model_dump(mode="json", exclude_none=True) for item in cv.education],
        "projects": [
            {
                "index": index,
                **item.model_dump(
                    mode="json",
                    exclude_none=True,
                    exclude={"url", "organization_or_supervisor", "bullet_points"},
                ),
                "bullet_points": [
                    {"index": number, "text": text}
                    for number, text in enumerate(item.bullet_points)
                ],
            }
            for index, item in enumerate(cv.projects)
        ],
        "certifications": [
            item.model_dump(mode="json", exclude_none=True) for item in cv.certifications
        ],
        "languages": [
            item.model_dump(mode="json", exclude_none=True)
            for item in without_attested(cv).languages
        ],
    }


def job_context(job: JobPosting) -> dict[str, Any]:
    """The job posting for the prompt (what the posting parser found, nothing else)."""
    return job.model_dump(mode="json")


def gap_context(
    forbidden: list[ForbiddenTerm], usable: list[str], keep: Sequence[str] = ()
) -> dict[str, Any]:
    """The gap analysis for the prompt: what the candidate lacks, may use and must keep."""
    return {
        "forbidden_terms": [
            {
                "requirement": item.requirement,
                "importance": IMPORTANCE[item.kind],
                "also_written_as": [form for form in item.forms if form != item.requirement],
            }
            for item in forbidden
        ],
        "usable_keywords": usable,
        "summary_must_keep": list(keep),
    }
