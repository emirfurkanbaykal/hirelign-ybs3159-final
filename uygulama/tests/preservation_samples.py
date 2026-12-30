"""A synthetic CV with every section, for the preservation tests (S7-2).

Every name, company, e-mail and number is fictional: never a real person's data.
"""

import copy
from typing import Any

from app.schemas.cv import CV
from tests.optimization_samples import sample_payload

SUMMARY = (
    "Backend developer with 4 years of experience building Python APIs and Docker services, "
    "which cut hosting costs by 30%."
)


def full_payload() -> dict[str, Any]:
    """The optimization sample CV with the sections of schema v2 added."""
    payload = copy.deepcopy(sample_payload())
    payload["summary"] = SUMMARY
    payload["education"] = [
        {
            "institution": "Ornek University",
            "degree": "BSc",
            "field_of_study": "Computer Engineering",
            "start_date": "2016-09",
            "end_date": "2020-06",
            "gpa": "3.4/4.0",
            "highlights": ["Ranked 12th of 140 graduates"],
        },
        {
            "institution": "Sample Institute",
            "degree": "Certificate",
            "start_date": "2020-07",
            "end_date": "2020-12",
        },
    ]
    payload["projects"] = [
        {
            "name": "Bike Demand Forecast",
            "description": "Forecast of the demand of 35 city bike stations.",
            "technologies": ["Python", "scikit-learn"],
            "role": "Team lead",
            "organization_or_supervisor": "Prof. Example Person",
            "start_date": "2020-02",
            "end_date": "2020-06",
            "bullet_points": ["Reached a 12% lower error than the baseline."],
        },
        {"name": "Open Source Cli", "technologies": ["Go"], "start_date": "2021-03"},
    ]
    payload["certifications"] = [
        {"name": "Cloud Practitioner", "issuer": "Example Cloud", "date": "03/2022"}
    ]
    payload["languages"] = [
        {"name": "Turkish", "proficiency": "Native"},
        {"name": "English", "proficiency": "C1"},
    ]
    payload["leadership_and_volunteering"] = [
        {
            "organization": "Example Robotics Club",
            "role": "Vice President",
            "start_date": "2018-09",
            "end_date": "2019-06",
            "bullet_points": ["Organized 3 workshops for 80 students."],
        }
    ]
    payload["references"] = [
        {
            "name": "Ada Example",
            "title": "Engineering Manager",
            "organization": "Globex Ltd",
            "email": "ada.example@example.com",
            "phone": "+90 555 000 00 01",
        },
        {"name": "Ben Sample", "title": "Professor", "organization": "Ornek University"},
    ]
    return payload


def full_cv(**changes: Any) -> CV:
    return CV.model_validate(full_payload() | changes)
