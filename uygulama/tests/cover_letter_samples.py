"""Samples for the cover letter tests: a candidate, a job, a good draft in two languages."""

from collections.abc import Sequence
from typing import Any

from app.schemas.cover_letter import CoverLetterDraft, LetterBrief
from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from tests.optimization_samples import sample_cv, sample_job
from tests.test_decision_engine import scoring_result

CV_ = sample_cv()
JOB = sample_job().model_copy(update={"job_title": "Backend Engineer"})
SCORING = scoring_result(70, ("Kubernetes",), ("Terraform",))
STRONGEST = ["Python", "FastAPI", "PostgreSQL", "Docker"]


def draft(
    company: str | None = "Acme Corp",
    title: str | None = "Backend Engineer",
    language: str = "en",
    **changes: Any,
) -> CoverLetterDraft:
    """A good letter for the sample CV: the facts are the CV's, the target is injected."""
    if language == "tr":
        where = f"{company} bünyesindeki" if company else "kuruluşunuzdaki"
        role = f"{title} pozisyonuna" if title else "açık pozisyona"
        team = f"{company} bünyesindeki {title} ekibine" if company and title else "ekibinize"
        data: dict[str, Any] = {
            "hook": f"{where} {role} başvuruyorum. Globex Ltd'de Backend Developer olarak, bir "
            "backend ekibinin güvendiği Python ve FastAPI servislerini geliştiriyor ve "
            "sürdürüyorum.",
            "value_proposition": "Globex Ltd'de 20 iç ekibe hizmet veren REST API'leri Python ve "
            "FastAPI ile geliştirdim; SQL sorgularını yeniden yazarak rapor üretim süresini 12 "
            "dakikadan 3 dakikaya düşürdüm. Araç setimde ayrıca PostgreSQL ve Docker bulunuyor.",
            "call_to_action": f"{team} nasıl katkı sağlayabileceğimi sizinle görüşmek isterim. "
            "Zaman ayırdığınız ve başvurumu değerlendirdiğiniz için teşekkür ederim.",
            "skills_highlighted": list(STRONGEST),
        }
    else:
        at = f"at {company}" if company else "at your organization"
        position = f"the {title} position" if title else "the open position"
        team = f"the {title} team at {company}" if company and title else "your team"
        data = {
            "hook": f"I am applying for {position} {at}. As a Backend Developer at Globex Ltd, I "
            "build and maintain the Python and FastAPI services that a backend team depends on.",
            "value_proposition": "At Globex Ltd I built REST APIs in Python with FastAPI that "
            "serve 20 internal teams, and I cut report generation time from 12 minutes to 3 "
            "minutes by rewriting SQL queries. My toolkit also includes PostgreSQL and Docker, "
            "which I use to package services.",
            "call_to_action": f"I would welcome a conversation about how I can contribute to "
            f"{team}. Thank you for your time and consideration.",
            "skills_highlighted": list(STRONGEST),
        }
    return CoverLetterDraft.model_validate(data | changes)


def with_paragraph(base: CoverLetterDraft, which: str, text: str) -> CoverLetterDraft:
    """``base`` with one paragraph replaced (no validation: the checks must catch bad ones)."""
    return base.model_copy(update={which: text})


def brief(**changes: Any) -> LetterBrief:
    data: dict[str, Any] = {
        "language": "en",
        "company_name": "Acme Corp",
        "job_title": "Backend Engineer",
        "strongest_skills": list(STRONGEST),
        "forbidden_terms": [
            {"requirement": "Kubernetes", "forms": ["Kubernetes", "k8s", "kube"]},
            {"requirement": "Terraform", "forms": ["Terraform"]},
        ],
    }
    return LetterBrief.model_validate(data | changes)


class ScriptedLetters:
    """A letter generator that returns scripted drafts (or raises) and remembers its inputs."""

    def __init__(self, *script: CoverLetterDraft | Exception, repeat_last: bool = False) -> None:
        self._script = list(script)
        self._repeat = repeat_last
        self.feedback: list[tuple[str, ...]] = []
        self.briefs: list[LetterBrief] = []
        self.cvs: list[CV] = []

    @property
    def calls(self) -> int:
        return len(self.feedback)

    async def generate(
        self, cv: CV, brief: LetterBrief, *, feedback: Sequence[str] = ()
    ) -> CoverLetterDraft:
        self.feedback.append(tuple(feedback))
        self.briefs.append(brief)
        self.cvs.append(cv)
        if not self._script:
            raise AssertionError("the generator was called more often than scripted")
        item = self._script[0] if self._repeat else self._script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def job_with(title: str | None) -> JobPosting:
    return JOB.model_copy(update={"job_title": title})
