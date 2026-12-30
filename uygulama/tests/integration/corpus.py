"""The CVs that go round the trip: mock CVs, the golden set, and the hard shapes."""

from dataclasses import dataclass
from typing import Any

from app.core.phrasing import Language
from scripts.render_cv import SAMPLE_CV
from scripts.render_pdf import TURKISH_CV, long_cv
from tests.golden_set.loader import bundled_golden_set

# Shapes that stress the template. Each one is inside what plain text can express (see the limits at
# the end of ``ats_reader.py``); a shape outside them would fail for any rule-based reader.
EDGE: dict[str, dict[str, Any]] = {
    "commas-in-names": {
        "contact": {
            "full_name": "Zeynep Kaya",
            "email": "zeynep.kaya@example.com",
            "phone": "+90 (532) 000-00-00",
            "location": "Istanbul, Türkiye",
            "linkedin_url": "linkedin.com/in/zeynep-kaya",
            "github_url": "github.com/zeynepkaya",
            "website_url": "https://zeynepkaya.example.com",
        },
        "summary": "Engineer, manager, and mentor; 100% focused on R&D.",
        "education": [
            {
                "institution": "University of California, Berkeley",
                "location": "Berkeley, California, USA",
                "degree": "Master of Science",
                "field_of_study": "Computer Science",
                "start_date": "2015-08",
                "end_date": "2017-05",
                "gpa": "3.9 / 4.0",
                "highlights": ["Thesis: parsing, ranking, and retrieval."],
            }
        ],
        "work_experience": [
            {
                "company": "Acme, Inc.",
                "location": "Istanbul, Türkiye",
                "job_title": "Lead Engineer",
                "start_date": "2020-01",
                "end_date": "Present",
                "bullet_points": [
                    "Led R&D for 5 teams, 100% on schedule.",
                    "Built C# and C++ services.",
                ],
            }
        ],
        "skills": {
            "technical_skills": ["Excel (pivot tables, VLOOKUP)", "C#", "C++", "Node.js", ".NET"],
            "soft_skills": ["Problem solving"],
        },
    },
    "every-date-shape": {
        "contact": {"full_name": "Date Tester", "email": "dates@example.com"},
        "work_experience": [
            {
                "company": "StartOnly",
                "job_title": "Dev",
                "start_date": "2018-06",
                "bullet_points": ["Did the first thing."],
            },
            {
                "company": "EndOnly",
                "job_title": "Dev",
                "end_date": "2019-12",
                "bullet_points": ["Did the second thing."],
            },
            {
                "company": "SameYear",
                "job_title": "Dev",
                "start_date": "2020",
                "end_date": "2020",
                "bullet_points": ["Did the third thing."],
            },
            {
                "company": "FreeForm",
                "job_title": "Dev",
                "start_date": "Spring 2017",
                "end_date": "2017-09",
                "bullet_points": ["Did the fourth thing."],
            },
        ],
        "education": [
            {"institution": "Grad School", "degree": "B.Sc.", "end_date": "2016"},
            {"institution": "Open University", "degree": "Certificate", "start_date": "2015-02"},
        ],
    },
    "special-characters": {
        "contact": {"full_name": "Jörg Ångström-Núñez", "email": "jorg@example.com"},
        "summary": (
            "Official, efficient workflows; Straße, Øresund, señor, “quotes”, ‘single’, "
            "5 € — 100% ™."
        ),
        "work_experience": [
            {
                "company": "R&D <Labs> & Co",
                "job_title": "Staff Engineer",
                "start_date": "2019-01",
                "end_date": "2021-06",
                "bullet_points": [
                    "Certified the office's flow of 3 < 5 and 7 > 2 & more.",
                    'Saved 5 € per "unit".',
                ],
            }
        ],
        "skills": {
            "technical_skills": ["C#", "C++", "F#", "Node.js", "ASP.NET", "R"],
            "soft_skills": ["Efficiency"],
        },
    },
    "projects-of-every-shape": {
        "contact": {"full_name": "Project Person", "email": "projects@example.com"},
        "summary": "A developer whose work is mostly open-source projects of many shapes.",
        "projects": [
            {"name": "Alpha", "technologies": ["Python"]},
            {"name": "Beta", "technologies": ["C, C++", "Rust"], "description": "A systems tool."},
            {
                "name": "Gamma",
                "technologies": ["Go"],
                "url": "https://example.com/gamma",
                "bullet_points": ["Shipped it."],
            },
            {
                "name": "Delta",
                "technologies": ["Java"],
                "description": "Just a description.",
                "bullet_points": ["One.", "Two."],
            },
        ],
    },
    "certificates-and-languages": {
        "contact": {"full_name": "Cert Person", "email": "certs@example.com"},
        "certifications": [
            {"name": "Certified, Advanced Practitioner", "issuer": "Org, Inc.", "date": "2021-03"},
            {"name": "Plain Certificate"},
            {"name": "Named Certificate", "issuer": "Some Issuer"},
            {"name": "Dated Certificate", "date": "2019"},
        ],
        "languages": [{"name": "English"}, {"name": "German", "proficiency": "B2"}],
    },
    "lean-entries": {
        "contact": {"full_name": "Lean Entries", "email": "lean@example.com"},
        "work_experience": [
            {
                "company": "Alpha Ltd",
                "job_title": "Developer",
                "start_date": "2020-01",
                "end_date": "2021-01",
            },
            {
                "company": "Beta Ltd",
                "job_title": "Operator",
                "start_date": "2018-01",
                "end_date": "2019-12",
            },
        ],
        "education": [
            {
                "institution": "School One",
                "degree": "BA",
                "field_of_study": "History",
                "end_date": "2016",
            },
            {
                "institution": "School Two",
                "degree": "MA",
                "field_of_study": "Art",
                "end_date": "2018",
            },
        ],
    },
    "long-contact-items": {
        "contact": {
            "full_name": "Long Item",
            "email": "long.item@example.com",
            "website_url": "https://example.com/" + "a-long-path/" * 4 + "end",
            "github_url": "https://github.com/" + "x" * 50,
        },
        "skills": {"technical_skills": ["Python", "SQL", "Docker", "Git", "Linux", "Bash", "Rust"]},
    },
    "no-name": {
        "contact": {"email": "anonymous@example.com", "location": "Ankara, Türkiye"},
        "summary": "A candidate who did not give a name, with a summary long enough to count.",
        "work_experience": [
            {
                "company": "Initech",
                "job_title": "Platform Engineer",
                "start_date": "2019-04",
                "end_date": "Present",
                "bullet_points": [
                    "Ran the cluster.",
                    "Wrote the deployment tooling.",
                    "Cut the cost by 20%.",
                ],
            }
        ],
        "skills": {"technical_skills": ["Go", "Kubernetes", "PostgreSQL", "Terraform"]},
    },
    "no-summary-only-skills-and-languages": {
        "contact": {
            "full_name": "Skills Only",
            "email": "skills.only@example.com",
            "location": "Izmir, Türkiye",
        },
        "skills": {
            "technical_skills": ["Python", "SQL", "Docker", "Git"],
            "soft_skills": ["Teamwork", "Writing"],
        },
        "languages": [
            {"name": "Turkish", "proficiency": "Native"},
            {"name": "English", "proficiency": "C1"},
        ],
    },
}


@dataclass(frozen=True)
class Case:
    """A CV, in the language of the headings it is rendered with."""

    id: str
    data: dict[str, Any]
    language: Language


def corpus() -> list[Case]:
    cases = [
        Case("mock-en", SAMPLE_CV, "en"),
        Case("mock-with-turkish-headings", SAMPLE_CV, "tr"),
        Case("turkish-mock", TURKISH_CV, "tr"),
        Case("turkish-mock-with-english-headings", TURKISH_CV, "en"),
        Case("long-14-positions-en", long_cv(14), "en"),
        Case("long-14-positions-tr", long_cv(14), "tr"),
    ]
    cases += [Case(f"edge:{name}", data, "en") for name, data in EDGE.items()]
    cases += [Case("edge:commas-in-names-tr", EDGE["commas-in-names"], "tr")]
    for golden in bundled_golden_set().cases:
        data = golden.cv.model_dump(mode="json")
        cases += [
            Case(f"golden:{golden.id}:en", data, "en"),
            Case(f"golden:{golden.id}:tr", data, "tr"),
        ]
    return cases


CASES = corpus()
EXAMPLES = {case.id: case for case in CASES}
