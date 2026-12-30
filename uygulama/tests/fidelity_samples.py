"""The synthetic full CV of the fidelity tests (S7-7): every section of schema v2, all invented."""

import copy
from typing import Any

from tests.preservation_samples import full_payload

SUMMARY_POINTS = [
    "Built payment APIs used by 20 internal teams.",
    "Cut hosting costs by 30%.",
    "Led a team of 4 engineers.",
]
CONFIRMED = "Kubernetes"  # a skill the person adds and confirms themselves (S7-6)


def fidelity_payload() -> dict[str, Any]:
    """The full CV as a person would have it on file: summary points, groups, every section."""
    data = copy.deepcopy(full_payload())
    data["contact"] = {
        "full_name": "Ayşe Yılmaz",
        "email": "ayse.yilmaz@example.com",
        "phone": "+90 532 000 00 00",
        "location": "Istanbul, Türkiye",
    }
    data["summary"] = "\n".join(SUMMARY_POINTS)
    data["work_experience"][0]["subtitle"] = "Platform team | Supervisor: Dr. Example"
    data["skills"] = {
        "technical_skills": ["Python", "FastAPI", "PostgreSQL", "Docker", "Terraform"],
        "soft_skills": ["Teamwork"],
        "categories": [
            {"name": "Languages", "skills": ["Python"]},
            {"name": "Tools", "skills": ["Docker", "PostgreSQL"]},
        ],
    }
    return data


def confirm(payload: dict[str, Any], skill: str = CONFIRMED) -> dict[str, Any]:
    """What the Job match tab does when the person ticks a skill: list it and mark it."""
    result = copy.deepcopy(payload)
    result["skills"]["technical_skills"].append(skill)
    result["skills"]["user_attested"] = [skill]
    return result
