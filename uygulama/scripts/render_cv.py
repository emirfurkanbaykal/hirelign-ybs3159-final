"""Render a CV as a Harvard-style HTML document (and look at it in a browser).

Usage (from the project root):

    python -m scripts.render_cv
    python -m scripts.render_cv --input my_cv.json --output cv.html --language tr

Without ``--input`` a built-in mock CV (valid against the CV schema, with long texts and several
projects, so the page breaks show) is rendered. The result is one self-contained HTML file: open
it in a browser, or print it to PDF (A4). The file goes to ``local_data/`` (not under version
control) unless you choose another path. Nothing is sent anywhere.
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.core.rendering import RenderingError
from app.schemas.cv import CV
from app.services.rendering import build_harvard_renderer

DEFAULT_OUTPUT = Path("local_data") / "harvard_sample.html"

LONG_BULLET = (
    "Designed and delivered a multi-tenant reporting platform used by 40 internal and external "
    "teams, covering data ingestion, validation, scheduling, access control, auditing and a "
    "self-service interface, and documented every decision so that new engineers could join the "
    "project within a week."
)

SAMPLE_CV: dict[str, Any] = {
    "contact": {
        "full_name": "Ayşe Yılmaz",
        "email": "ayse.yilmaz@example.com",
        "phone": "+90 532 000 00 00",
        "location": "Ankara, Türkiye",
        "linkedin_url": "linkedin.com/in/ayse-yilmaz-example",
        "github_url": "https://github.com/ayse-example",
    },
    "summary": (
        "Backend developer with six years of experience building and operating Python services "
        "for finance and logistics teams. Comfortable with the whole delivery chain: design, "
        "implementation, testing, deployment and support."
    ),
    "education": [
        {
            "institution": "Middle East Technical University",
            "location": "Ankara",
            "degree": "B.Sc.",
            "field_of_study": "Computer Engineering",
            "start_date": "2014-09",
            "end_date": "2018-06",
            "gpa": "3.42 / 4.00",
            "highlights": ["Graduation project: a route planner for city buses (graded AA)."],
        },
        {
            "institution": "Ankara Science High School",
            "degree": "High school diploma",
            "start_date": "2010",
            "end_date": "2014",
        },
    ],
    "work_experience": [
        {
            "company": "Globex Ltd",
            "location": "Ankara",
            "job_title": "Senior Backend Developer",
            "start_date": "2022-09",
            "end_date": "Present",
            "bullet_points": [
                "Built REST APIs in Python with FastAPI that serve 20 internal teams.",
                "Cut report generation time from 12 minutes to 3 minutes by rewriting SQL queries.",
                LONG_BULLET,
                "Packaged services with Docker and automated releases with a CI pipeline.",
                "Mentored three junior developers through code reviews and pairing sessions.",
            ],
        },
        {
            "company": "Acme Corp",
            "location": "Istanbul",
            "job_title": "Backend Developer",
            "start_date": "2020-03",
            "end_date": "2022-08",
            "bullet_points": [
                "Maintained internal REST APIs written in Python and PostgreSQL.",
                "Wrote unit and integration tests with pytest, raising coverage from 41% to 78%.",
                "Migrated a legacy batch job to a queue-based worker without downtime.",
                "Prepared the incident reports and the runbooks used by the on-call engineers.",
            ],
        },
        {
            "company": "Initech Yazılım A.Ş.",
            "location": "Ankara",
            "job_title": "Junior Developer",
            "start_date": "2018-07",
            "end_date": "2020-02",
            "bullet_points": [
                "Implemented customer-facing features for a logistics web application.",
                "Fixed more than 150 defects and reviewed the work of two interns.",
            ],
        },
    ],
    "projects": [
        {
            "name": "Open-source invoice parser",
            "technologies": ["Python", "pdfplumber", "pytest"],
            "url": "https://github.com/ayse-example/invoice-parser",
            "description": "A small library that reads invoices from PDF files into typed objects.",
            "bullet_points": ["Used by two companies; 300 stars; maintained since 2021."],
        },
        {
            "name": "Bus arrival predictor",
            "technologies": ["Python", "scikit-learn"],
            "description": "A model that predicts bus arrival times from historical GPS data.",
            "bullet_points": ["Reduced the average prediction error from 4.1 to 2.7 minutes."],
        },
        {
            "name": "Personal finance tracker",
            "technologies": ["TypeScript", "React", "SQLite"],
            "bullet_points": ["Imports bank statements and categorizes spending automatically."],
        },
        {
            "name": "Kitchen inventory app",
            "technologies": ["Flutter"],
            "description": "A mobile app that tracks groceries and expiry dates.",
        },
    ],
    "skills": {
        "technical_skills": ["Python", "FastAPI", "PostgreSQL", "Docker", "pytest", "Git", "SQL"],
        "soft_skills": ["Teamwork", "Mentoring", "Technical writing"],
    },
    "certifications": [
        {
            "name": "AWS Certified Cloud Practitioner",
            "issuer": "Amazon Web Services",
            "date": "2021-05",
        },
        {"name": "Professional Scrum Master I", "issuer": "Scrum.org", "date": "2020"},
    ],
    "languages": [
        {"name": "Turkish", "proficiency": "Native"},
        {"name": "English", "proficiency": "Fluent"},
        {"name": "German", "proficiency": "Basic"},
    ],
}


def main(argv: Sequence[str] | None = None) -> int:
    """Run the script. Returns the process exit code."""
    parser = argparse.ArgumentParser(
        prog="python -m scripts.render_cv", description=(__doc__ or "").split("\n")[0]
    )
    parser.add_argument(
        "--input", type=Path, help="a CV as JSON (the CV schema); default: the mock CV"
    )
    parser.add_argument(
        "--output", type=Path, default=DEFAULT_OUTPUT, help="where to write the HTML"
    )
    parser.add_argument(
        "--language", choices=["en", "tr"], default="en", help="headings and months"
    )
    args = parser.parse_args(argv)

    try:
        if args.input is None:
            cv = CV.model_validate(SAMPLE_CV)
        else:
            cv = CV.model_validate_json(args.input.read_text(encoding="utf-8"))
        html = build_harvard_renderer().render_html(cv, language=args.language)
    except OSError as error:
        print(f"HATA: dosya okunamadı: {error}")
        return 1
    except ValidationError as error:
        print(f"HATA: CV şemaya uymuyor ({error.error_count()} sorun):\n{error}")
        return 1
    except RenderingError as error:
        print(f"HATA: {error.message}")
        return 1

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(html, encoding="utf-8")
    source = "the mock CV" if args.input is None else str(args.input)
    print(f"Rendered {source} ({len(html):,} characters) to {args.output}")
    print("Open it in a browser; print it to PDF on A4 to see the page breaks.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
