"""Samples for the uplift tests: a posting whose requirements one CV names but does not list."""

from app.schemas.job_posting import JobPosting


def uplift_job() -> JobPosting:
    """Four mandatory skills (``pytest`` is in the sample CV's text, not in its skill list)."""
    return JobPosting(
        job_title="Backend Engineer",
        mandatory_skills=["Python", "FastAPI", "PostgreSQL", "pytest"],
        preferred_skills=["Docker"],
    )
